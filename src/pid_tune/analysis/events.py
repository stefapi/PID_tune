"""Flight Events: session-local, native frame indices, half-open intervals."""

from bisect import bisect_right
from dataclasses import dataclass, replace

import numpy as np

from ..blackbox.settings import AXES
from .explorer import Traces
from .stop_response import BandChange, StopResponse, band_change, measure
from .timeline import intervals

PROFILE = "acro-events-v1"


@dataclass(frozen=True)
class Gas:
    minimum: float
    before: float | None
    state: str
    recovery: bool


@dataclass(frozen=True)
class Event:
    kind: str
    axis: str
    first: int
    anchor: int
    stop: int
    at_us: int
    direction: int
    amplitude: float
    duration_ms: float
    view: tuple[int, int]
    gas: Gas | None
    partial: bool
    plateau: bool = False
    opposite: float | None = None
    gyro_delay_ms: float | None = None
    passage: int = 0
    response: StopResponse | None = None
    bands: tuple[BandChange, ...] = ()


@dataclass(frozen=True)
class Timeline:
    events: tuple[Event, ...]
    missing: tuple[str, ...]
    status: str
    method: str = PROFILE


def _gas(t, g, k):
    if g is None:
        return None
    a, b = t.searchsorted([t[k] - 150000, t[k] + 150001])
    samples = g[a:b]
    if not np.all((samples >= 0) & (samples <= 100)):
        return None
    low = float(samples.min())
    state = "low" if low <= 5 else "held" if np.ptp(samples) < 10 else "variable"
    # Use the last minimum before recovery, including a sustained low plateau.
    minima = np.flatnonzero(samples == low)
    highs = np.flatnonzero(samples >= low + 20 - 1e-9)
    recovery = False
    if len(highs):
        prev = np.searchsorted(minima, highs) - 1
        valid = prev >= 0
        recovery = bool(
            np.any(t[a + highs[valid]] - t[a + minima[prev[valid]]] <= 200000)
        )
    before = None
    if k > a:
        before = float(np.trapezoid(g[a : k + 1], t[a : k + 1]) / (t[k] - t[a]))
    return Gas(low, before, state, recovery)


def _rotations(t, x):
    neutral = abs(x) <= 40
    last = -250000
    holds = []
    for k, end in intervals(neutral):
        if t[min(end, len(t) - 1)] - t[k] < 60000:
            continue
        holds.append(k)
        if not k or t[k] - last < 250000:
            continue
        first = int(t.searchsorted(t[k] - 150000))
        if first == k:
            continue
        peak = first + int(abs(x[first:k]).argmax())
        sign = int(np.sign(x[peak]))
        if abs(x[peak]) < 150 or np.any(sign * x[peak:k] < -40):
            continue
        last = t[k]
        stop = int(t.searchsorted(t[k] + 60000, side="left"))
        plateau_end = peak + int(np.argmax(x[peak : k + 1] != x[peak]))
        plateau = bool(t[plateau_end] - t[peak] >= 10000)
        yield (
            "stop",
            peak,
            k,
            min(stop + 1, end),
            sign,
            float(abs(x[peak])),
            plateau,
            None,
        )
    strong = np.flatnonzero(abs(x) >= 150)
    changes = np.flatnonzero(np.diff(np.sign(x[strong])))
    for pos in changes:
        a, b = map(int, strong[pos : pos + 2])
        pos_hold = bisect_right(holds, a)
        if t[b] - t[a] > 200000 or (pos_hold < len(holds) and holds[pos_hold] < b):
            continue
        sign = int(np.sign(x[a]))
        k = a + int(np.flatnonzero(sign * x[a : b + 1] <= 0)[0])
        start = int(t.searchsorted(t[b] - 200000))
        before = float(np.max(sign * x[start : a + 1]))
        yield "reverse", a, k, b + 1, sign, before, False, float(abs(x[b]))


def _throttle(t, g, cancelled):
    # Only an actual change can cross a threshold. Search the native history,
    # including unchanged samples at either edge of the 200 ms window.
    changes = np.flatnonzero(np.diff(g)) + 1
    starts = t.searchsorted(t[changes] - 200000)
    active = None
    for i, (a, b) in enumerate(zip(starts, changes, strict=True)):
        if i % 2048 == 0 and cancelled():
            raise InterruptedError
        sign = 1 if g[b] > g[b - 1] else -1
        history = g[a:b]
        if not len(history):
            continue
        offset = history[::-1].argmin() if sign > 0 else history[::-1].argmax()
        first = int(b - 1 - offset)
        if sign * (g[b] - g[first]) < 20 - 1e-9:
            continue
        if active and active[3] == sign and first <= active[2]:
            start, k, _, _ = active
            active = (start, k, int(b), sign)
        else:
            if active:
                yield active
            active = (first, int(b), int(b), sign)
    if active:
        yield active


def _segment(t, commands, gyros, gas, offset, cancelled):
    result = []
    for axis, values in commands.items():
        if cancelled():
            raise InterruptedError
        throttle = axis == "gas"
        valid = (values >= 0) & (values <= 100) if throttle else np.isfinite(values)
        for lo, hi in intervals(valid):
            time = t[lo:hi]
            x = values[lo:hi]
            if throttle:
                items = (
                    ("throttle", a, k, b + 1, d, float(d * (x[b] - x[a])), False, None)
                    for a, k, b, d in _throttle(time, x, cancelled)
                )
            else:
                items = _rotations(time, x)
            for kind, a, k, b, d, amp, plateau, opposite in items:
                at = int(time[k])
                left, right = map(int, time.searchsorted([at - 300000, at + 500001]))
                delay = None
                if kind == "reverse" and axis in gyros:
                    y = d * gyros[axis][lo + a : lo + right]
                    hits = np.flatnonzero((y[:-1] > 0) & (y[1:] <= 0))
                    if len(hits) and np.isfinite(y[: hits[0] + 2]).all():
                        delay = float(time[a + hits[0] + 1] - at) / 1000
                base = offset + lo
                end = k if kind == "stop" else b - 1
                result.append(
                    Event(
                        kind,
                        axis,
                        base + a,
                        base + k,
                        base + b,
                        at,
                        d,
                        amp,
                        float(time[end] - time[a]) / 1000,
                        (base + left, base + right),
                        _gas(time, gas[lo:hi] if gas is not None else None, k),
                        bool(at - time[0] < 150000 or time[-1] - at < 150000),
                        plateau,
                        opposite,
                        delay,
                    )
                )
    return sorted(result, key=lambda e: (e.anchor, e.axis))


def detect(time, commands, gyros, gas, ranges, cancelled=lambda: False):
    """All ranges are continuous free-flight intervals from the importer."""
    signals = dict(commands)
    if gas is not None:
        signals["gas"] = gas
    missing = tuple(k for k in (*AXES, "gas") if k not in signals)
    if not signals:
        return Timeline((), missing, "missing")
    if not ranges:
        return Timeline((), missing, "excluded")
    events = []
    passage = 0
    for start, stop in ranges:
        sl = slice(start, stop)
        segment = _segment(
            time[sl],
            {k: v[sl] for k, v in signals.items()},
            {k: v[sl] for k, v in gyros.items()},
            gas[sl] if gas is not None else None,
            start,
            cancelled,
        )
        anchor = None
        axes = set()
        for e in segment:
            if anchor is None or e.at_us - anchor > 20000 or e.axis in axes:
                passage += 1
                anchor = e.at_us
                axes.clear()
            axes.add(e.axis)
            events.append(replace(e, passage=passage))
    return Timeline(tuple(events), missing, "ok" if events else "empty")


def analyze_session(cache, session, cancelled=lambda: False):
    if not session["capabilities"]["clock_valid"]:
        return Timeline((), (), "clock")
    names = [f"{field}[{i}]" for field in ("setpoint", "gyroADC") for i in range(3)]
    motor_names = [
        k
        for k in session["capabilities"]["conversions"]
        if k.startswith("motorPercent[")
    ]
    data = Traces(
        cache / session["arrow"], session, [*names, "setpoint[3]", *motor_names]
    )

    def axes(field):
        return {
            axis: data.values[key]
            for i, axis in enumerate(AXES)
            if (key := f"{field}[{i}]") in data.channels
            and data.channels[key].unit == "deg/s"
        }

    gas = (
        data.values.get("setpoint[3]")
        if session["capabilities"]["mixer_throttle"]
        else None
    )
    time = data.time.astype(np.int64, copy=False)
    commands, gyros = axes("setpoint"), axes("gyroADC")
    ranges = session["free_flight_ranges"]
    timeline = detect(time, commands, gyros, gas, ranges, cancelled)
    boundaries = {b: "segment" for _, b in ranges}
    boundaries.update(dict.fromkeys(map(int, data.cuts), "break"))
    boundaries[len(time)] = "end"
    events = []
    for event in timeline.events:
        if cancelled():
            raise InterruptedError
        a, b = event.view
        sl = slice(a, b)
        k = event.anchor - a
        axis = event.axis
        if event.kind == "stop" and axis in gyros:
            response = measure(
                time[sl],
                commands[axis][sl],
                gyros[axis][sl],
                {name: data.values[name][sl] for name in motor_names},
                k,
                event.direction,
                boundaries.get(b, "missing"),
            )
            event = replace(event, response=response)
        elif event.kind == "throttle":
            bands = tuple(
                band_change(
                    name,
                    time[sl],
                    commands[name][sl] if name in commands else None,
                    gyros[name][sl] if name in gyros else None,
                    k,
                    session.get("measured_hz"),
                )
                for name in AXES
            )
            event = replace(event, bands=bands)
        events.append(event)
    return replace(timeline, events=tuple(events))
