"""Summarize clocks and flight modes in bounded Arrow batches."""

import itertools
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path

import numpy as np
import pyarrow as pa

from .headers import Session, nominal_hz

AXES = [f"setpoint[{i}]" for i in range(3)]
COLUMNS = ["time", "flightModeFlags", "debug[0]", *AXES]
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


def _summarize(
    batches: Batches, names: list[str], session: Session, breaks: set[int]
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
    if AXES[0] not in names:
        warnings.add("missing_setpoint")
    if session.headers.get("blackbox_high_resolution", "0") not in {"0", "1"}:
        warnings.add("unknown_scale")
    has_flags = "flightModeFlags" in names and session.family != "unknown"
    if not has_flags:
        warnings.add("unknown_arming")
    detect = (
        has_flags
        and session.family == "2025.12.x"
        and session.headers.get("debug_mode") == "97"
        and "debug[0]" in names
    )
    axes = all(n in names for n in AXES)
    armed: list[list[int]] = []
    sweeps: list[dict] = []
    edges = [0]
    offset = 0
    last = result["first_us"]
    active: dict = {}
    pending = iter(sorted(b for b in breaks if b > 0))
    cut = next(pending, None)

    def finish():
        if not active:
            return
        size = active["end"] - active["start"]
        if active["high"] - active["low"] < 30000 or size < 2:
            warnings.add("unconfirmed_chirp")
        else:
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
        boundary = delta <= 0
        if period:
            boundary |= delta > 1.5 * period
        if not offset:
            boundary[0] = False
        while cut is not None and cut < offset + len(times):
            boundary[cut - offset] = True
            cut = next(pending, None)
        cuts = np.flatnonzero(boundary)
        edges.extend((cuts + offset).tolist())
        last = int(times[-1])
        if has_flags:
            column = batch.column("flightModeFlags")
            if column.null_count:
                warnings.add("incomplete_arming")
            flags = column.fill_null(0).to_numpy()
            if detect:
                phase = batch.column("debug[0]").to_numpy()
                rates = [batch.column(name).to_numpy() for name in AXES] if axes else []
            # A change in batch alone must not end an arm period or a sweep.
            left = 0
            for right in [*cuts.tolist(), len(times)]:
                if right > left:
                    for a, b in intervals((flags[left:right] & 1) != 0):
                        start = offset + left + a
                        if armed and armed[-1][1] == start and not boundary[left + a]:
                            armed[-1][1] = offset + left + b
                        else:
                            armed.append([start, offset + left + b])
                    if detect:
                        for a, b in intervals((flags[left:right] & 64) != 0):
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
    result.update(
        nominal_hz=nominal,
        continuous_ranges=[[a, b] for a, b in itertools.pairwise(edges)],
        armed_ranges=armed if has_flags else None,
        chirp=sweeps if detect else None,
        warnings=sorted(warnings),
    )
    return result


def timeline(data: pa.Table, session: Session) -> dict:
    return _summarize(
        lambda: iter(data.to_batches()), data.column_names, session, set()
    )


def file_timeline(path: Path, session: Session, breaks: set[int]) -> dict:
    # OSFile releases each batch after use. Project away unrelated PID/motor data.
    with pa.OSFile(str(path), "rb") as source:
        schema = pa.ipc.open_file(source).schema
        selected = [i for i, name in enumerate(schema.names) if name in COLUMNS]
        reader = pa.ipc.open_file(
            source,
            options=pa.ipc.IpcReadOptions(included_fields=selected, use_threads=False),
        )

        def batches():
            for i in range(reader.num_record_batches):
                yield reader.get_batch(i)

        result = _summarize(batches, schema.names, session, breaks)
        result["fields"] = {
            field.name: {k.decode(): v.decode() for k, v in field.metadata.items()}
            for field in schema
        }
        return result
