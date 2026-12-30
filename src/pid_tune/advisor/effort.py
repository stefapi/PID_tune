"""Exploratory follow-up checks. No gain, cutoff or confidence calibration."""

from dataclasses import asdict

import numpy as np

from ..analysis.effort import motor_limits, summarize, throttle_ranges
from ..analysis.timeline import intervals
from ..blackbox.settings import AXES
from .observations import link


def focus(timing, hz):
    # A two-to-one difference is a reading aid, not a significance test.
    if not timing or timing.reduction_pct is None or timing.frames < hz:
        return "insufficient"
    if timing.weak or timing.at_limit:
        return "weak" if timing.weak else "limit"
    if timing.reduction_pct >= 200 / 3:
        return "delay"
    if timing.reduction_pct <= 100 / 3:
        return "residual"
    return "mixed"


def assess(data, excluded, cancelled):
    session, values = data.session, data.values
    hz = session.get("measured_hz")
    if (
        not hz
        or not session["capabilities"]["mixer_throttle"]
        or "setpoint[3]" not in values
    ):
        return {}
    ranges = throttle_ranges(values["setpoint[3]"], session["free_flight_ranges"])
    if not ranges:
        return {}
    motors = motor_limits(values, ranges, session["parameters"]["motorOutput"]["value"])
    result = {}
    for i, axis in enumerate(AXES):
        names = [f"setpoint[{i}]", f"gyroADC[{i}]"]
        if not all(
            k in data.channels and data.channels[k].unit == "deg/s" for k in names
        ):
            continue
        e = summarize(
            data.time, values, i, axis, ranges, hz, motors, cancelled, excluded=excluded
        )
        if e is None:
            continue
        # The link illustrates one continuous run. The totals cover all runs.
        x, y = (values[k] for k in names)
        valid = np.isfinite(x) & np.isfinite(y)
        a, b = max(
            ((lo + l, lo + r) for lo, hi in ranges for l, r in intervals(valid[lo:hi])),
            key=lambda r: r[1] - r[0],
        )
        ref = link(
            data,
            axis,
            a,
            b,
            a,
            [*names, f"error[{i}]", f"axisD[{i}]", "setpoint[3]", "motorMargin"],
        )
        result[axis] = asdict(e) | {
            "profile": "acro-effort-v1",
            "focus": focus(e.timing, hz),
            "reference": ref,
            "minimum_throttle_pct": 15,
            "band_hz": [80, 300],
        }
    return result
