"""Descriptive tuning sweeps. Never infer a control from a filename."""

from collections import defaultdict
from dataclasses import dataclass, field
from statistics import mean, median

import numpy as np

from ..blackbox.firmware import advisor_supported
from ..blackbox.settings import AXES, SESSION_READINGS
from .effort import Effort, motor_limits, summarize
from .explorer import Traces
from .timeline import intervals

SLIDERS = {
    "FF": "simplified_feedforward_gain",
    "I": "simplified_i_gain",
    "D": "simplified_d_gain",
    "Master": "simplified_master_multiplier",
}
Cell = tuple[int, int, int]
Values = dict[Cell, list[tuple[float, float | None]]]


@dataclass(eq=False)
class Sample:
    session: dict
    uid: str | None
    mode: str
    battery: float | None
    cells: dict[str, Values]
    effort: dict[str, Effort | None] = field(default_factory=dict)

    @property
    def key(self):
        return self.session["sha256"], self.session["offset"], self.mode

    def value(self, key):
        return self.session["parameters"].get(key, {}).get("value")

    def gains(self, axis):
        pid = self.value(axis + "PID") or {}
        return {
            **pid,
            "FF": (self.value("ff_weight") or {}).get(axis),
            "Dmax": (self.value("d_max") or {}).get(axis),
        }


def rms(x):
    return float(np.sqrt(np.mean(x * x)))


def windows(values, idx, ranges, hz):
    """Match the audit at 1 kHz, keeping durations constant at other rates."""
    target, gyro, d = (
        values.get(f"{k}[{idx}]") for k in ("setpoint", "gyroADC", "axisD")
    )
    size, lag = round(hz * 0.25), max(1, round(hz * 0.010))
    cells: Values = defaultdict(list)
    if target is None or gyro is None or size <= lag:
        return cells
    gas = values["setpoint[3]"]
    for first, stop in ranges:
        for j in range(first, stop - size + 1, size):
            w = slice(j, j + size)
            x = target[w].astype(float)
            e = x - gyro[w]
            if not np.all(np.isfinite(e)):
                continue
            cmd = rms(x)
            if cmd < 50:
                continue
            slope = rms(x[lag:] - x[:-lag])
            key = (
                int(cmd // 50),
                int(slope // 10),
                int(np.mean(gas[w], dtype=float) // 10),
            )
            effort = (
                rms(d[w].astype(float))
                if d is not None and np.isfinite(d[w]).all()
                else None
            )
            cells[key].append((100 * rms(e) / cmd, effort))
    return cells


def collect(cache, flights, cancelled=lambda: False):
    result = []
    seen = set()
    for flight in flights:
        if cancelled():
            raise InterruptedError
        s = flight.log
        if (
            flight.key in seen
            or not advisor_supported(s)
            or not s["capabilities"]["clock_valid"]
            or not s.get("measured_hz")
        ):
            continue
        seen.add(flight.key)
        fields = s["fields"]
        if fields.get("setpoint[3]", {}).get("unit") != "%":
            continue
        names = ["setpoint[3]", "vbatLatest", "motorMin", "motorMax"]
        for i in range(3):
            pair = [f"setpoint[{i}]", f"gyroADC[{i}]"]
            if all(fields.get(k, {}).get("unit") == "deg/s" for k in pair):
                names.extend([*pair, f"axisD[{i}]"])
        traces = Traces(cache / s["arrow"], s, names)
        values = traces.values
        gas = values["setpoint[3]"]
        for mode, key in (("acro", "free_flight_ranges"), ("angle", "angle_ranges")):
            if not s.get(key):
                continue
            ranges: list[tuple[int, int]] = []
            for a, b in s[key]:
                ranges.extend(
                    (a + l, a + r)
                    for l, r in intervals(np.isfinite(gas[a:b]) & (gas[a:b] >= 15))
                )
            vbat = values.get("vbatLatest")
            voltage = None
            if vbat is not None and ranges:
                v = np.concatenate([vbat[a:b] for a, b in ranges])
                v = v[np.isfinite(v) & (v > 0)]
                if len(v):
                    voltage = float(np.median(v))
            cells = {
                axis: windows(values, i, ranges, s["measured_hz"])
                for i, axis in enumerate(AXES)
            }
            motors = motor_limits(
                values, ranges, s["parameters"]["motorOutput"]["value"]
            )
            effort = {
                axis: summarize(
                    traces.time,
                    values,
                    i,
                    axis,
                    ranges,
                    s["measured_hz"],
                    motors,
                    cancelled,
                )
                for i, axis in enumerate(AXES)
            }
            result.append(Sample(s, flight.uid, mode, voltage, cells, effort))
    return result


def changes(samples):
    """Compare native sliders and effective coefficients independently."""
    keys = set().union(*(s.session["parameters"] for s in samples))
    varied = {
        k
        for k in keys - SESSION_READINGS
        if any(s.value(k) != samples[0].value(k) for s in samples)
    }
    changed = []
    for axis in AXES:
        gains = [s.gains(axis) for s in samples]
        for k in ("P", "I", "D", "Dmax", "FF"):
            if len({g.get(k) for g in gains}) > 1:
                changed.append((axis, k))
    other = (
        varied
        - {a + "PID" for a in AXES}
        - {"ff_weight", "d_min", "d_max", "debug_mode"}
    )
    return changed, sorted(other)


def presets(samples):
    """Suggest groups only for a single changing control, allowing repeats."""
    result = []
    for control, slider in SLIDERS.items():
        buckets = defaultdict(list)
        for sample in samples:
            s = sample.session
            if sample.value(slider) is None or any(
                sample.value(k) is None
                for k in ("rollPID", "pitchPID", "yawPID", "ff_weight", "d_max")
            ):
                continue
            stable = tuple(
                sorted(
                    (k, v["raw"])
                    for k, v in s["parameters"].items()
                    if k not in SESSION_READINGS
                    and k not in {slider, "debug_mode", "ff_weight", "d_min", "d_max"}
                    and not k.endswith("PID")
                )
            )
            buckets[
                sample.uid, s["firmware"], s.get("board"), sample.mode, stable
            ].append(sample)
        for group in buckets.values():
            # No battery chemistry or cell count inferred from raw voltage.
            bands: list[list[Sample]] = []
            for row in sorted(group, key=lambda x: x.battery or 0):
                if not bands or (row.battery or 0) > 1.15 * (bands[-1][0].battery or 0):
                    bands.append([])
                bands[-1].append(row)
            for band in bands:
                if len({s.value(slider) for s in band}) < 2:
                    continue
                changed, _ = changes(band)
                # Repeated slider positions must give the same coefficient
                # on each axis, even if the outcome metrics differ.
                if any(
                    len({(s.value(slider), s.gains(axis)[term]) for s in band})
                    != len({s.value(slider) for s in band})
                    for axis, term in changed
                ):
                    continue
                terms = {k for _, k in changed}
                expected = {"D", "Dmax"} if control == "D" else {control}
                if not terms or (control != "Master" and not terms <= expected):
                    continue
                if control == "Master" and len(terms) < 2:
                    continue
                result.append(
                    (control, sorted(band, key=lambda s: (s.value(slider), s.key)))
                )
    return result


def blockers(samples):
    reasons = []
    if len({s.mode for s in samples}) > 1:
        reasons.append("mode")
    if len({s.uid for s in samples if s.uid}) > 1:
        reasons.append("profile")
    if len({(s.session["firmware"], s.session.get("board")) for s in samples}) > 1:
        reasons.append("hardware")
    voltages = [s.battery for s in samples if s.battery]
    if voltages and max(voltages) > 1.15 * min(voltages):
        reasons.append("battery")
    return reasons


def compare(samples, axis):
    """One vote per shared class, regardless of the duration of a flight."""
    if len({s.key[:2] for s in samples}) < 2 or blockers(samples):
        return [], []
    common = sorted(set.intersection(*(set(s.cells[axis]) for s in samples)))
    rows = []
    for s in samples:
        data = s.cells[axis]
        counts = [len(data[k]) for k in common]
        scores = [median(err for err, _ in data[k]) for k in common]
        efforts = [
            median(d for _, d in data[k] if d is not None)
            for k in common
            if all(d is not None for _, d in data[k])
        ]
        rows.append(
            (
                counts,
                mean(scores) if scores else None,
                mean(efforts) if common and len(efforts) == len(common) else None,
            )
        )
    return common, rows
