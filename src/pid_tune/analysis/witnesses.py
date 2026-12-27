"""Symmetric eligibility gates for Acro stops. No response channels are loaded."""

from dataclasses import dataclass, field, replace

import numpy as np

from ..blackbox.settings import AXES
from ..storage.annotations import Identity, history
from ..storage.profiles import rpm_view
from . import events
from .explorer import Traces
from .witness_inputs import Inputs, context, extract, optional_channels

PROFILE = "acro-witness-v1"
LIMITS = (20.0, 30.0, 10.0)


@dataclass(frozen=True)
class Stop:
    source: tuple[str, int]
    identity: Identity
    view: tuple[int, int]
    peak: float
    duration_ms: float
    gas_mean: float | None
    gas_state: str
    plateau: bool
    blocked: bool
    complete_input: bool
    inputs: Inputs = field(default_factory=Inputs)


@dataclass(frozen=True)
class Pool:
    session: dict
    stops: tuple[Stop, ...]
    reason: str = ""


@dataclass(frozen=True)
class Comparison:
    candidate: Stop
    peak_pct: float
    duration_ms: float
    gas_points: float | None
    refusals: tuple[str, ...]

    @property
    def eligible(self):
        return not self.refusals


def source(session):
    return session["sha256"], session["offset"]


def describe(session, method, e, time, gas, records):
    """Use only the preceding 150 ms, including the left boundary by interpolation."""
    key = Identity.of(method, e)
    left = e.at_us - 150000
    complete = int(time[e.view[0]]) <= left
    mean = None
    state = "unknown"
    if complete and gas is not None:
        start = (
            e.view[0]
            + int(time[e.view[0] : e.anchor + 1].searchsorted(left, side="right"))
            - 1
        )
        t = time[start : e.anchor + 1].astype(np.int64, copy=True)
        g = gas[start : e.anchor + 1].astype(float, copy=True)
        if len(t) >= 2 and np.all((g >= 0) & (g <= 100)) and np.all(np.diff(t) > 0):
            g[0] = np.interp(left, t[:2], g[:2])
            t[0] = left
            mean = float(np.trapezoid(g, t) / 150000)
            state = "low" if g.min() <= 5 else "held" if np.ptp(g) < 10 else "variable"
    return Stop(
        source(session),
        key,
        e.view,
        e.amplitude,
        e.duration_ms,
        mean,
        state,
        e.plateau,
        key in records and records[key][0].blocked,
        complete,
    )


def load(cache, session, cancelled=lambda: False):
    if cancelled():
        raise InterruptedError
    caps = session["capabilities"]
    if not caps["clock_valid"]:
        return Pool(session, (), "clock")
    ranges = session["free_flight_ranges"]
    if not ranges:
        return Pool(session, (), "no_acro")
    view = rpm_view(cache, session)
    optional = optional_channels(view)
    data = Traces(
        cache / session["arrow"],
        view,
        [f"setpoint[{i}]" for i in range(4)] + optional,
    )
    commands = {
        axis: data.values[k]
        for i, axis in enumerate(AXES)
        if (k := f"setpoint[{i}]") in data.channels and data.channels[k].unit == "deg/s"
    }
    if not commands:
        return Pool(session, (), "no_commands")
    gas = data.values.get("setpoint[3]") if caps["mixer_throttle"] else None
    time = data.time.astype(np.int64, copy=False)
    # Gas transitions and gyro response are irrelevant for detecting rotation stops.
    timeline = events.detect(time, commands, {}, None, ranges, cancelled)
    records = history(cache, session)
    stops = []
    for e in timeline.events:
        if cancelled():
            raise InterruptedError
        if e.kind == "stop":
            stop = describe(session, timeline.method, e, time, gas, records)
            stops.append(
                replace(stop, inputs=extract(view, data, e, commands, gas, optional))
            )
    return Pool(session, tuple(stops), "" if stops else "no_stops")


def refresh_motor_inputs(cache, pool, view, cancelled):
    """Keep the original stop identities and commands when local pole counts change."""
    names = [name for name in optional_channels(view) if name.startswith("motorHz[")]
    data = Traces(cache / view["arrow"], view, names) if names else None
    stops = []
    for stop in pool.stops:
        if cancelled():
            raise InterruptedError
        hz = (
            context(view, data, stop.view[0], stop.identity, names)[0] if data else None
        )
        stops.append(replace(stop, inputs=replace(stop.inputs, motor_hz=hz)))
    return replace(pool, stops=tuple(stops))


def compare(
    a: Stop, b: Stop, *, strict=False, confirmed=False, opposite=False
) -> Comparison:
    reasons = []
    same = a.source == b.source
    if same:
        if a.identity == b.identity:
            reasons.append("self")
        elif max(a.view[0], b.view[0]) < min(a.view[1], b.view[1]):
            reasons.append("overlap")
    elif not confirmed:
        reasons.append("machine")
    if a.blocked or b.blocked:
        reasons.append("excluded")
    if (
        a.identity.method != b.identity.method
        or a.identity.kind != "stop"
        or b.identity.kind != "stop"
    ):
        reasons.append("method")
    if a.identity.axis != b.identity.axis:
        reasons.append("axis")
    if a.identity.direction != (
        -b.identity.direction if opposite else b.identity.direction
    ):
        reasons.append("direction")
    if not a.complete_input or not b.complete_input:
        reasons.append("short")
    peak = 100 * abs(a.peak - b.peak) / max(a.peak, b.peak)
    duration = abs(a.duration_ms - b.duration_ms)
    gas = None
    if a.gas_mean is None or b.gas_mean is None:
        reasons.append("unknown_gas")
    else:
        gas = abs(a.gas_mean - b.gas_mean)
        if a.gas_state != b.gas_state:
            reasons.append("regime")
    for key, value, limit in zip(
        ("peak", "duration", "gas"), (peak, duration, gas), LIMITS, strict=True
    ):
        if value is not None and value > limit * (0.5 if strict else 1) + 1e-9:
            reasons.append(key)
    return Comparison(b, peak, duration, gas, tuple(reasons))


def search(origin, pools, *, strict=False, confirmed=(), opposite=False):
    """Source session first. Chronological within each session, without ranking."""
    seen = set()
    for pool in sorted(pools, key=lambda p: source(p.session) != origin.source):
        key = source(pool.session)
        if key in seen:
            continue
        seen.add(key)
        for stop in pool.stops:
            yield compare(
                origin,
                stop,
                strict=strict,
                confirmed=key in confirmed,
                opposite=opposite,
            )
