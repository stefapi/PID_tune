"""Descriptive between-file variation at fixed settings and common Acro stops."""

from collections import defaultdict
from dataclasses import dataclass
from math import isfinite
from statistics import median

from pid_tune import i18n

from ..analysis.trends import Summary, trends
from ..storage.profiles import live_flights
from .recurrence import exclusion
from .uncertainty import Estimate, medians


@dataclass(frozen=True)
class Spread:
    estimate: Estimate
    extent: tuple[float, float] | None


@dataclass(frozen=True)
class AxisReview:
    axis: str
    files: int
    totals: dict[tuple[str, int], Summary]
    paired: dict[tuple[str, int], Summary]
    spreads: tuple[Spread, ...]


def summarize_files(active, paired):
    """Keep the anchor out of estimates. Never drop a censored session."""
    groups = defaultdict(list)
    for (sha, _), summary in sorted(paired.items()):
        if sha != active[0]:
            groups[sha].append(summary.metrics)
    count = paired[active].count
    width = len(paired[active].metrics)
    empty = Spread(Estimate(0), None)
    if not groups or not count or any(s.count != count for s in paired.values()):
        return len(groups), (empty,) * width
    complete = [
        i
        for i in range(width)
        if all(
            s.metrics[i] is not None and isfinite(s.metrics[i]) for s in paired.values()
        )
    ]
    spreads = [empty] * width
    if complete:
        rows = [
            tuple(median(s[i] for s in sessions) for i in complete)
            for sessions in groups.values()
        ]
        estimates = medians(rows, len(complete))
        for i, estimate, values in zip(
            complete, estimates, zip(*rows, strict=True), strict=True
        ):
            extent = (min(values), max(values)) if len(rows) > 1 else None
            spreads[i] = Spread(estimate, extent)
    return len(groups), tuple(spreads)


def variation(cache, sessions, active, axes, *, cancelled=lambda: False):
    """Reject stale associations rather than silently narrowing the cohort."""
    flights = live_flights(cache, sessions)
    reference = next((f for f in flights if f.key == active), None)
    if not reference or any(exclusion(reference, f) for f in flights):
        raise ValueError(i18n.text("Uncomparable configuration"))
    results = []
    for axis in axes:
        if cancelled():
            raise InterruptedError
        totals, paired = trends(cache, sessions, axis, active, cancelled)
        files, spreads = summarize_files(active, paired)
        results.append(AxisReview(axis, files, totals, paired, spreads))
    return results
