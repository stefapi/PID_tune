"""Blind ranking of compatible Acro stops. Smaller distances are closer."""

from dataclasses import dataclass, replace

import numpy as np

from ..blackbox.settings import AXES
from .witnesses import Comparison, Stop, search

PROFILE = "acro-witness-distance-v1"
VISIBLE = 5


@dataclass(frozen=True)
class Component:
    key: str
    difference: float | None
    unit: str
    normalized: float | None
    used: bool


@dataclass(frozen=True)
class Match:
    comparison: Comparison
    distance: float
    components: tuple[Component, ...]


@dataclass(frozen=True)
class Ranking:
    matches: tuple[Match, ...]
    refused: tuple[Comparison, ...]

    @property
    def visible(self):
        return self.matches[:VISIBLE]


def _rms(y):
    return float(np.sqrt(np.mean(y * y)))


def _measure(a: Stop, c: Comparison, include_motor, include_cell):
    b = c.candidate
    peak = max(a.peak, b.peak)
    delta = np.asarray(a.inputs.series) - np.asarray(b.inputs.series)
    primary = delta[0]
    # Ten-millisecond secants reduce sensitivity to isolated RC steps.
    slope = (primary[10:] - primary[:-10]) / 0.010
    parts = []

    def add(key, diff, unit, scale):
        parts.append(Component(key, diff, unit, diff / scale, True))

    add("peak", abs(a.peak - b.peak), "°/s", peak)
    add("shape", _rms(primary), "°/s", peak)
    add("slope", _rms(slope), "°/s²", peak / 0.010)
    for axis, row in zip(
        (k for k in AXES if k != a.identity.axis), delta[1:3], strict=True
    ):
        add(axis, _rms(row), "°/s", peak)
    add("gas", _rms(delta[3]), "pts", 100.0)
    for key, unit, used in (
        ("motor_hz", "Hz", include_motor),
        ("cell_v", "V", include_cell),
    ):
        x, y = getattr(a.inputs, key), getattr(b.inputs, key)
        diff = normalized = None
        if x is not None and y is not None:
            diff = abs(x - y)
            normalized = diff / max(x, y)
        parts.append(Component(key, diff, unit, normalized, used))
    values = [p.normalized for p in parts if p.used]
    return Match(c, sum(values) / len(values), tuple(parts))


def rank(origin, pools, *, strict=False, confirmed=(), excluded=(), opposite=False):
    candidates = []
    refused = []
    for c in search(
        origin, pools, strict=strict, confirmed=confirmed, opposite=opposite
    ):
        if "self" in c.refusals:
            continue
        if (c.candidate.source, c.candidate.identity) in excluded:
            c = replace(c, refusals=(*c.refusals, "pair_excluded"))
        if not c.eligible:
            refused.append(c)
            continue
        missing = tuple(
            dict.fromkeys((*origin.inputs.missing, *c.candidate.inputs.missing))
        )
        if missing or not origin.inputs.series or not c.candidate.inputs.series:
            refused.append(replace(c, refusals=missing or ("missing_inputs",)))
            continue
        candidates.append(c)
    contexts = [origin.inputs, *(c.candidate.inputs for c in candidates)]
    motor = all(x.motor_hz is not None for x in contexts)
    cell = all(x.cell_v is not None for x in contexts)
    matches = [_measure(origin, c, motor, cell) for c in candidates]

    def order(m):
        b = m.comparison.candidate
        return (
            m.distance,
            b.source != origin.source,
            b.source,
            b.identity.at_us,
            b.identity.anchor,
        )

    return Ranking(tuple(sorted(matches, key=order)), tuple(refused))
