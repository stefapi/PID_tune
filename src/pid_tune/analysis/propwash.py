"""Exploratory Acro throttle transients with within-flight throttle controls."""

from dataclasses import dataclass

import numpy as np

from pid_tune import i18n

from ..blackbox.settings import AXES
from ..storage.annotations import Identity, history
from .diagnostics import quiet_windows
from .events import detect
from .explorer import Traces
from .noise import spectra
from .stop_response import band_change


@dataclass(frozen=True)
class Episode:
    seconds: float
    change: float
    gas: float
    gyro: tuple
    command: tuple
    late: float | None
    background: float | None
    controls: int
    status: str
    time_ms: np.ndarray
    measured: np.ndarray
    requested: np.ndarray
    throttle: np.ndarray


def classify(gyro, command, background, late, maneuver, mixed):
    before, after = gyro
    if after < max(25, 4 * before):
        return "stable"
    if mixed:
        return "multiple"
    if maneuver or max(command) > after / 4:
        return "pilot"
    if background is None:
        return "unmatched"
    if after < 4 * background:
        return "background"
    if late is None:
        return "short"
    return "transient" if late <= after / 2 else "persistent"


def measure(
    time, gyro, command, gas, ranges, rate, changes, blocked, first_us, cancelled
):
    levels, powers = quiet_windows(
        time, gyro, command, gas, ranges, rate, changes, cancelled
    )
    size = 2 * round(rate / 8)
    anchors = np.array([e.anchor for e in changes])
    rows = []
    for e in changes:
        if cancelled():
            raise InterruptedError
        if e.anchor in blocked:
            continue
        a, b = e.view
        k = e.anchor
        band = band_change(e.axis, time[a:b], command[a:b], gyro[a:b], k - a, rate)
        if band.reason:
            continue
        start = k - size
        end = k + size
        level = float(gas[k:end].mean())
        controls = powers[abs(levels - level) <= 10]
        baseline = float(np.percentile(controls, 75)) if len(controls) >= 8 else None
        late = None
        if end + size <= b:
            power = spectra(time, gyro, rate, [(end, end + size)]).band(20, 90)
            if len(power) and np.isfinite(command[end : end + size]).all():
                late = float(power[0])
                end += size
        sl = slice(start, end)
        mixed = anchors.searchsorted(end) - anchors.searchsorted(start) > 1
        maneuver = np.max(np.abs(command[sl])) > 40
        status = classify(band.gyro, band.target, baseline, late, maneuver, mixed)
        rows.append(
            Episode(
                (e.at_us - first_us) / 1e6,
                e.amplitude * e.direction,
                level,
                band.gyro,
                band.target,
                late,
                baseline,
                len(controls),
                status,
                (time[sl] - e.at_us) / 1000,
                gyro[sl].copy(),
                command[sl].copy(),
                gas[sl].copy(),
            )
        )
    return sorted(
        rows,
        key=lambda r: (r.status != "transient", r.status != "persistent", -r.gyro[1]),
    )


def analyze(cache, session, cancelled=lambda: False):
    rate = session.get("measured_hz")
    caps = session["capabilities"]
    ranges = session["free_flight_ranges"]
    if not caps["clock_valid"] or not ranges or not caps["mixer_throttle"]:
        raise ValueError(
            i18n.text(
                "It takes a free Acro passage with a valid clock and recorded throttle."
            )
        )
    if not rate or not 180 <= rate <= 100000:
        raise ValueError(
            i18n.text("Sample rate too low or unknown for the 20–90 Hz band.")
        )
    names = [f"{field}[{i}]" for i in range(3) for field in ("setpoint", "gyroADC")]
    data = Traces(cache / session["arrow"], session, [*names, "setpoint[3]"])
    gas = data.values.get("setpoint[3]")
    if gas is None:
        raise ValueError(i18n.text("Throttle are not recorded."))
    time = data.time.astype(np.int64, copy=False)
    timeline = detect(time, {}, {}, gas, ranges, cancelled)
    changes = timeline.events
    if not changes:
        raise ValueError(
            i18n.text(
                "No throttle variation of at least 20 points in 200 ms in free Acro."
            )
        )
    reviews = history(cache, session)
    blocked = {
        e.anchor
        for e in changes
        if (items := reviews.get(Identity.of(timeline.method, e))) and items[0].blocked
    }
    results = {}
    for i, axis in enumerate(AXES):
        keys = (f"gyroADC[{i}]", f"setpoint[{i}]")
        if all(k in data.channels and data.channels[k].unit == "deg/s" for k in keys):
            results[axis] = measure(
                time,
                *(data.values[k] for k in keys),
                gas,
                ranges,
                rate,
                changes,
                blocked,
                session["first_us"],
                cancelled,
            )
        else:
            results[axis] = []
    return results
