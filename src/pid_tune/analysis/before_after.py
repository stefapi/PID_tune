"""Descriptive A/B measurements on independent, input-matched Acro stops."""

from dataclasses import dataclass

import numpy as np

from pid_tune import i18n

from ..blackbox.settings import AXES
from ..storage.annotations import pair_exclusions
from ..storage.profiles import live_flights
from .contributions import _damping
from .explorer import Traces
from .stop_response import measure
from .witness_ranking import rank
from .witnesses import load, source

GRID = np.arange(-100, 151)


@dataclass(frozen=True)
class Sample:
    curve: np.ndarray
    rebound: float
    settled: float | None
    error: float
    noise: float | None
    relative_s: float = 0.0
    inverse_dps: float | None = None
    margin: float | None = None


@dataclass(frozen=True)
class Result:
    count: int
    curves: tuple
    metrics: tuple
    pairs: tuple[tuple[Sample, Sample], ...] = ()


class NoMatchedStops(ValueError):
    """Both logs were read but no compatible stops remained."""


def aggregate(pairs):
    if not pairs:
        raise NoMatchedStops(
            i18n.text(
                "No comparable stop on this axis. Try another axis or two flights with similar maneuvers and throttle."
            )
        )
    curves = tuple(
        np.median([s.curve for s in side], axis=0) for side in zip(*pairs, strict=True)
    )
    metrics = []
    for field in ("rebound", "settled", "error", "noise"):
        valid = [
            (getattr(a, field), getattr(b, field))
            for a, b in pairs
            if getattr(a, field) is not None and getattr(b, field) is not None
        ]
        # Missing settling times are censored. Do not silently drop slow stops.
        values = (
            tuple(np.median(valid, axis=0))
            if len(valid) == len(pairs)
            else (None, None)
        )
        metrics.append(values)
    return Result(len(pairs), curves, tuple(metrics), tuple(pairs))


def samples(cache, pool, axis, cancelled, *, margins=False):
    s = pool.session
    i = AXES.index(axis)
    target, gyro, d = f"setpoint[{i}]", f"gyroADC[{i}]", f"axisD[{i}]"
    names = [target, gyro, d]
    if margins:
        names.append("motorMargin")
    data = Traces(cache / s["arrow"], s, names)
    if any(
        k not in data.channels or data.channels[k].unit != "deg/s"
        for k in (target, gyro)
    ):
        raise ValueError(i18n.text("Setpoint or gyro unavailable on this axis."))
    result = {}
    for stop in pool.stops:
        if cancelled():
            raise InterruptedError
        key = stop.identity
        if key.axis != axis or stop.blocked or not stop.complete_input:
            continue
        a, b = stop.view
        if np.any((data.cuts > a) & (data.cuts < b)):
            continue
        t = data.time[a:b].astype(np.int64)
        x = data.values[target][a:b]
        y = data.values[gyro][a:b]
        if np.any(np.diff(t) <= 0) or not np.isfinite(x).all():
            continue
        response = measure(
            t, x, y, {}, key.anchor - a, key.direction, horizon_us=150000
        )
        if response is None or response.duration_ms != 150 or response.opposing_input:
            continue
        relative = t - key.at_us
        first = relative.searchsorted(-100000, side="right") - 1
        last = relative.searchsorted(150000) + 1
        if first < 0 or last > len(t) or not np.isfinite(y[first:last]).all():
            continue
        curve = np.interp(GRID * 1000, relative, y) * key.direction
        noise = None
        if d in data.channels:
            sl = slice(first, last)
            _, power, _, _ = _damping(
                t[sl],
                y[sl],
                data.values[d][a:b][sl],
                np.diff(t[sl]) / 1e6,
                s.get("measured_hz"),
                a + first,
            )
            if power is not None:
                noise = float(np.sqrt(power))
        margin = None
        if margins and "motorMargin" in data.channels:
            margin = float(np.min(data.values["motorMargin"][a + first : a + last]))
        result[key] = Sample(
            curve,
            100 * response.inverse_dps / stop.peak,
            response.settled_ms,
            response.rms,
            noise,
            (key.at_us - s["first_us"]) / 1e6,
            response.inverse_dps,
            margin,
        )
    return result


def compare(
    cache,
    sessions,
    axis,
    confirmed=False,
    cancelled=lambda: False,
    *,
    margins=False,
    audit=None,
):
    a, b = live_flights(cache, sessions)
    if a.key == b.key:
        raise ValueError(i18n.text("Select two separate sessions."))
    if a.uid and b.uid:
        if a.uid != b.uid:
            raise ValueError(
                i18n.text("Different profiles. Check the associations in My drones.")
            )
    elif not confirmed:
        raise ValueError(
            i18n.text("Confirm that both flights originate from the same drone.")
        )
    left, right = (load(cache, s, cancelled) for s in sessions)
    if left.reason or right.reason:
        raise ValueError(
            i18n.text("It takes two flights with a valid clock and free Acro stops.")
        )
    edges = ranked_edges(cache, left, right, axis, cancelled, audit=audit)
    if not edges:
        if audit is not None:
            audit.finish(left, right, axis, edges, {}, {}, {})
        return aggregate([])
    x, y = (
        samples(cache, pool, axis, cancelled, margins=margins) for pool in (left, right)
    )
    pairs = matched(edges, x, y)
    if audit is not None:
        audit.finish(left, right, axis, edges, x, y, pairs)
    return aggregate([(x[i], y[j]) for i, j in pairs.items()])


def ranked_edges(cache, left, right, axis, cancelled, *, opposite=False, audit=None):
    # Rank by the inputs only, before reading any gyro or D response.
    edges = []
    for stop in left.stops:
        if cancelled():
            raise InterruptedError
        if stop.identity.axis == axis and not stop.blocked:
            ranking = rank(
                stop,
                [right],
                confirmed={source(right.session)},
                excluded=pair_exclusions(cache, stop),
                opposite=opposite,
            )
            if audit is not None:
                audit.refused(stop, ranking.refused)
            edges.extend(
                (m.distance, stop.identity, m.comparison.candidate.identity)
                for m in ranking.matches
            )
    return sorted(edges, key=lambda edge: edge[0])


def matched(edges, x, y):
    pairs = {}
    used = set()
    for _, i, j in edges:
        if i in x and j in y and i not in pairs and j not in used:
            pairs[i] = j
            used.add(j)
    return pairs
