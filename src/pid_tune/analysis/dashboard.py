"""Summaries of the same full-session Acro measurements used by detail views."""

from dataclasses import dataclass

import numpy as np

from ..blackbox.settings import AXES

BANDS = ((20, 500), (20, 90), (100, 400))


@dataclass(frozen=True)
class Stops:
    total: int
    complete: int
    rebounds: int
    anchor: int | None


def stops(items, axis):
    events = [e for e in items if e.kind == "stop" and e.axis == axis]
    complete = [e for e in events if e.response and e.response.complete]
    hits = [e for e in complete if e.response.rebound]
    first = next(iter(hits or complete or events), None)
    return Stops(len(events), len(complete), len(hits), first.anchor if first else None)


def band(spec, low, high):
    if spec is None:
        return None
    n = spec.windows
    high = min(high, int(n.rate / 2))
    if (
        high <= low
        or not len(n.starts)
        or not np.any((n.frequency >= low) & (n.frequency <= high))
    ):
        return None
    return low, high, float(np.sqrt(n.band(low, high).mean()))


def summarize(stage, result):
    if stage == "events":
        timeline, items = result
        return (
            timeline,
            {a: stops(items, a) for a in AXES},
            len(timeline.events) - len(items),
        )
    if stage == "diagnostics":
        return result, [
            {a: band(result.spectra.get(a), lo, hi) for a in AXES} for lo, hi in BANDS
        ]
    return result
