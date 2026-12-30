"""Summarize clocks and flight modes in bounded Arrow batches."""

import itertools
from collections import Counter
from collections.abc import Callable, Iterator

import numpy as np
import pyarrow as pa

from ..blackbox.firmware import BF4
from ..blackbox.headers import Session, nominal_hz, resolution
from ..blackbox.settings import AXES as AXIS_NAMES
from .continuity import Continuity
from .flight_modes import ARM, CHIRP, LOGGING_RESUME, STATE_FIELDS, FlightModes

AXES = [f"setpoint[{i}]" for i in range(3)]
GYROS = [f"gyroADC[{i}]" for i in range(3)]
COLUMNS = ["time", "loopIteration", *STATE_FIELDS, "debug[0]", *AXES]
Batches = Callable[[], Iterator[pa.RecordBatch]]


def intervals(mask: np.ndarray) -> list[list[int]]:
    edges = np.flatnonzero(np.diff(mask.astype(np.int8), prepend=0, append=0))
    return edges.reshape(-1, 2).tolist()


def _clock(batches: Batches):
    # Count distinct positive periods instead of retaining the entire timestamp vector.
    counts: Counter[int] = Counter()
    first = last = 0
    offset = 0
    repeats = returns = 0
    for batch in batches():
        times = batch.column("time").to_numpy()
        if not len(times):
            continue
        deltas = np.diff(times, prepend=last)
        if not offset:
            first = int(times[0])
            deltas = deltas[1:]
        returns += int((deltas < 0).sum())
        repeats += int((deltas == 0).sum())
        values, freq = np.unique(deltas[deltas > 0], return_counts=True)
        counts.update(dict(zip(values.tolist(), freq.tolist())))
        last = int(times[-1])
        offset += len(times)
    if not offset:
        raise ValueError("no main frames")
    mid = counts.total()
    period = None
    measured = None
    gaps = 0
    if mid:
        # Exact median, including the average of the two central values.
        cumulative = 0
        middle: list[int] = []
        for dt in sorted(counts):
            end = cumulative + counts[dt]
            middle.extend(
                dt for rank in ((mid - 1) // 2, mid // 2) if cumulative <= rank < end
            )
            cumulative = end
        period = sum(middle) / 2
        valid = {dt: n for dt, n in counts.items() if dt <= 1.5 * period}
        nvalid = sum(valid.values())
        measured = round(1e6 * nvalid / sum(dt * n for dt, n in valid.items()), 2)
        gaps = mid - nvalid
    return {
        "frames": offset,
        "first_us": first,
        "last_us": last,
        "duration_s": None if returns else (last - first) / 1e6,
        "measured_hz": measured,
        "gaps": gaps,
        "counter_returns": returns,
        "duplicate_times": repeats,
    }, period


def summarize(
    batches: Batches,
    names: list[str],
    session: Session,
    breaks: set[int],
    events: list[dict] | None = None,
) -> dict:
    result, period = _clock(batches)
    nominal = nominal_hz(session.headers)
    measured = result["measured_hz"]
    warnings = set()
    if result["counter_returns"] or result["duplicate_times"] or period is None:
        warnings.add("invalid_clock")
    if measured and nominal and abs(measured / nominal - 1) > 0.1:
        warnings.add("unexpected_sample_rate")
    if result["gaps"]:
        warnings.add("gaps")
    if session.family == "unknown":
        warnings.add("unknown_firmware")
    if not all(axis in names for axis in AXES):
        warnings.add("missing_setpoint")
    if resolution(session) not in {"0", "1"}:
        warnings.add("unknown_scale")
    has_flags = "flightModeFlags" in names and session.family != "unknown"
    if not has_flags:
        warnings.add("unknown_arming")
    modern = session.family == "2025.12.x"
    debug = session.headers.get("debug_mode")
    configured = debug == "97" if modern and debug is not None else None
    detect = has_flags and configured is True and "debug[0]" in names
    axes = "unknown_scale" not in warnings and all(n in names for n in AXES)
    armed: list[list[int]] = []
    sweeps: list[dict] = []
    edges = [0]
    offset = 0
    last = result["first_us"]
    active: dict = {}
    events = events or []
    continuity = Continuity(
        session.headers,
        breaks,
        {e["frame"] for e in events if e["type"] == LOGGING_RESUME},
    )
    modes = FlightModes(session, events)
    angle_energy = np.zeros(3)
    angle_count = np.zeros(3, dtype=np.int64)
    angle_frames = 0

    def finish():
        if not active:
            return
        size = active["end"] - active["start"]
        if active["high"] - active["low"] < 30000 or size < 2:
            active.clear()
            return
        axis = None
        if axes:
            variance = active["squares"] / size - (active["sums"] / size) ** 2
            std = np.sqrt(np.maximum(0, variance))
            if max(std) > 2 * sorted(std)[1]:
                axis = ("roll", "pitch", "yaw")[int(np.argmax(std))]
        sweeps.append(
            {key: active[key] for key in ("start", "end", "start_us", "last_us")}
            | {"axis": axis}
        )
        active.clear()

    for batch in batches():
        times = batch.column("time").to_numpy()
        if not len(times):
            continue
        delta = np.diff(times, prepend=last)
        boundary = continuity.boundaries(batch, offset, delta, period)
        trusted = modes.add(batch, offset, boundary, times)
        if session.family in BF4 and "unknown_scale" not in warnings:
            # Slow-frame and event reconciliation already split unsafe intervals.
            # Clip even a segment merged across batches to this batch.
            for segment in reversed(modes.segments):
                if segment["end"] <= offset:
                    break
                if segment["excluded"] != "angle":
                    continue
                a = max(0, segment["start"] - offset)
                b = segment["end"] - offset
                angle_frames += b - a
                for i, (command, gyro) in enumerate(zip(AXES, GYROS, strict=True)):
                    if (
                        command not in batch.schema.names
                        or gyro not in batch.schema.names
                    ):
                        continue
                    target = (
                        batch.column(command)
                        .slice(a, b - a)
                        .to_numpy(zero_copy_only=False)
                    )
                    actual = (
                        batch.column(gyro)
                        .slice(a, b - a)
                        .to_numpy(zero_copy_only=False)
                    )
                    error = target.astype(float) - actual
                    valid = error[np.isfinite(error)]
                    angle_count[i] += len(valid)
                    angle_energy[i] += np.dot(valid, valid)
        cuts = np.flatnonzero(boundary)
        edges.extend((cuts + offset).tolist())
        last = int(times[-1])
        if has_flags:
            if (trusted < 0).any():
                warnings.add("incomplete_arming")
            flags = np.maximum(trusted, 0)
            if detect:
                phase = batch.column("debug[0]").to_numpy()
                rates = [batch.column(name).to_numpy() for name in AXES] if axes else []
            # A change in batch alone must not end an arm period or a sweep.
            left = 0
            for right in [*cuts.tolist(), len(times)]:
                if right > left:
                    for a, b in intervals((flags[left:right] & ARM) != 0):
                        start = offset + left + a
                        if armed and armed[-1][1] == start and not boundary[left + a]:
                            armed[-1][1] = offset + left + b
                        else:
                            armed.append([start, offset + left + b])
                    if detect:
                        for a, b in intervals(
                            (flags[left:right] & (ARM | CHIRP)) == (ARM | CHIRP)
                        ):
                            a += left
                            b += left
                            if active and active["end"] != offset + a:
                                finish()
                            if not active:
                                active.update(
                                    start=offset + a,
                                    start_us=int(times[a]),
                                    low=np.inf,
                                    high=-np.inf,
                                    sums=np.zeros(3),
                                    squares=np.zeros(3),
                                )
                            active.update(
                                end=offset + b,
                                last_us=int(times[b - 1]),
                                low=min(active["low"], int(phase[a:b].min())),
                                high=max(active["high"], int(phase[a:b].max())),
                            )
                            for i, rate in enumerate(rates):
                                values = rate[a:b].astype(float, copy=False)
                                active["sums"][i] += values.sum()
                                active["squares"][i] += np.dot(values, values)
                if right < len(times):
                    finish()
                left = right
        offset += len(times)
    finish()
    edges.append(offset)
    result.update(continuity.report())
    clock_error = next(
        (w for w in ("invalid_clock", "unexpected_sample_rate") if w in warnings), None
    )
    result.update(modes.report(clock_error, sweeps if detect else None))
    if angle_frames and not clock_error and np.any(angle_count):
        result["angle_tracking"] = {
            "frames": angle_frames,
            "rms_dps": {
                axis: round(float(np.sqrt(energy / n)), 3) if n else None
                for axis, energy, n in zip(
                    AXIS_NAMES, angle_energy, angle_count, strict=True
                )
            },
            "valid_frames": dict(zip(AXIS_NAMES, angle_count.tolist(), strict=True)),
        }
    for key in (
        "loop_counter_returns",
        "duplicate_loops",
        "missing_frames",
        "logging_pauses",
    ):
        if result[key]:
            warnings.add(key)
    if any("unexpected_counter" in item["reasons"] for item in result["interruptions"]):
        warnings.add("unexpected_counter")
    if result["missing_frames"] is None:
        warnings.add("unknown_counter_schedule")
    if any(
        seg["chirp_requested"] and not seg["chirp_confirmed"]
        for seg in result["flight_segments"]
    ):
        warnings.add("unconfirmed_chirp")
    result.update(
        nominal_hz=nominal,
        continuous_ranges=[[a, b] for a, b in itertools.pairwise(edges)],
        armed_ranges=armed if has_flags else None,
        chirp_supported_by_family=modern if session.family != "unknown" else None,
        chirp_debug_configured=configured,
        chirp=sweeps if detect else None,
        warnings=sorted(warnings),
    )
    return result


def timeline(
    data: pa.Table, session: Session, *, events: list[dict] | None = None
) -> dict:
    return summarize(
        lambda: iter(data.to_batches()), data.column_names, session, set(), events
    )
