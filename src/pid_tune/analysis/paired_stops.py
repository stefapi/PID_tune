"""Read the two responses only after selection. Keep native sample times."""

from dataclasses import dataclass, replace

import numpy as np

from pid_tune import i18n

from ..blackbox.settings import AXES
from . import events
from .explorer import Traces
from .stop_response import StopResponse, measure
from .witnesses import Stop, source

PROFILE = "acro-stop-pair-v1"
HARD_REFUSALS = {"self", "overlap", "machine", "method", "excluded", "pair_excluded"}


@dataclass(frozen=True)
class Side:
    stop: Stop
    file: str
    relative_s: float
    response: StopResponse
    end: str
    duration_ms: float


@dataclass(frozen=True)
class Metric:
    key: str
    unit: str
    a: float | None
    b: float | None
    reason: str = ""

    @property
    def delta(self):
        if self.reason or self.a is None or self.b is None:
            return None
        return self.b - self.a


@dataclass(frozen=True)
class Pair:
    a: Side
    b: Side
    refusals: tuple[str, ...] = ()
    method: str = PROFILE

    def swapped(self):
        return replace(self, a=self.b, b=self.a)

    @property
    def metrics(self):
        a, b = self.a.response, self.b.response
        reason = ""
        if a.duration_ms != b.duration_ms:
            reason = "duration"
        elif a.method != b.method:
            reason = "method"
        elif self.a.stop.identity.axis != self.b.stop.identity.axis:
            reason = "axis"
        elif self.a.stop.identity.direction != self.b.stop.identity.direction:
            reason = "direction"
        rows = []
        for key, unit in (
            ("maximum_deg", "°"),
            ("maximum_ms", "ms"),
            ("return_deg", "°"),
            ("overshoot_deg", "°"),
            ("inverse_dps", "°/s"),
            ("inverse_ms", "ms"),
            ("settled_ms", "ms"),
            ("rms", "°/s"),
            ("margin", "%"),
        ):
            x, y = getattr(a, key), getattr(b, key)
            missing = reason
            if key == "margin" and a.trace.motors.keys() != b.trace.motors.keys():
                missing = "motors"
            if x is None or y is None:
                missing = "unobserved"
            rows.append(Metric(key, unit, x, y, missing))
        return tuple(rows)


def _limit(side, us):
    trace = side.response.trace
    time = np.rint(trace.time_ms * 1000).astype(np.int64)
    r = measure(
        time,
        trace.target,
        trace.gyro,
        trace.motors,
        int(time.searchsorted(0)),
        side.stop.identity.direction,
        side.end,
        horizon_us=us,
    )
    if r is None or round(r.duration_ms * 1000) != us:
        raise ValueError(i18n.text("Incompatible durations for comparison."))
    return replace(side, response=r)


def align(a, b, refusals=()):
    if HARD_REFUSALS.intersection(refusals):
        raise ValueError(i18n.text("Pair excluded or incompatible."))
    if a.stop.source == b.stop.source and (
        a.stop.identity == b.stop.identity
        or max(a.stop.view[0], b.stop.view[0]) < min(a.stop.view[1], b.stop.view[1])
    ):
        raise ValueError(i18n.text("Identical stops or covering windows."))
    if a.stop.blocked or b.stop.blocked or a.response.method != b.response.method:
        raise ValueError(i18n.text("Exclusion or incompatible method."))
    us = round(min(a.duration_ms, b.duration_ms) * 1000)
    return Pair(_limit(a, us), _limit(b, us), refusals)


def read_side(cache, session, stop):
    key = stop.identity
    if (
        source(session) != stop.source
        or key.method != events.PROFILE
        or key.kind != "stop"
        or not session["capabilities"]["clock_valid"]
    ):
        raise ValueError(i18n.text("Stop reference incompatible with the session."))
    a, b = stop.view
    if not any(
        lo <= a <= key.anchor < b <= hi for lo, hi in session["free_flight_ranges"]
    ):
        raise ValueError(i18n.text("Stop off the range Acro continues."))
    i = AXES.index(key.axis)
    target, gyro = f"setpoint[{i}]", f"gyroADC[{i}]"
    motors = [
        k
        for k in session["capabilities"]["conversions"]
        if k.startswith("motorPercent[")
    ]
    data = Traces(cache / session["arrow"], session, [target, gyro, *motors])
    if any(
        k not in data.channels or data.channels[k].unit != "deg/s"
        for k in (target, gyro)
    ):
        raise ValueError(
            i18n.text("Setpoint or gyro absent or without compatible unit.")
        )
    if any(data.channels[k].unit != "%" for k in motors):
        motors = []
    if (
        int(data.time[key.anchor]) != key.at_us
        or np.any(np.diff(data.time[a:b].astype(np.int64)) <= 0)
        or np.any((a < data.cuts) & (data.cuts < b))
    ):
        raise ValueError(i18n.text("Anchor or continuity of the incompatible log."))
    boundary = (
        "end"
        if b == len(data.time)
        else "break"
        if b in data.cuts
        else "segment"
        if any(b == end for _, end in session["free_flight_ranges"])
        else "missing"
    )
    v = data.values
    response = measure(
        data.time[a:b],
        v[target][a:b],
        v[gyro][a:b],
        {k: v[k][a:b] for k in motors},
        key.anchor - a,
        key.direction,
        boundary,
    )
    if response is None:
        raise ValueError(i18n.text("Gyro response unavailable at this stop."))
    return Side(
        stop,
        session["file"],
        (key.at_us - session["first_us"]) / 1e6,
        response,
        response.end,
        response.duration_ms,
    )
