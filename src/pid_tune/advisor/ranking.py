"""Descriptive flight scores and independent, non-prescriptive calibration rankings."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import isfinite
from statistics import median

from .effects import Protocol, evaluate
from .gains import GUARDS, configuration
from .personal import Book
from .repeatability import review
from .uncertainty import medians, pair_intervals
from .variation import summarize_files

# Rebound, settling, tracking error, D noise, motor headroom. Preferences, not fitted gains.
WEIGHTS = {
    "balanced": (20, 20, 20, 20, 20),
    "freestyle": (40, 25, 15, 10, 10),
    "racing": (10, 30, 40, 5, 15),
    "cinematic": (20, 10, 20, 40, 10),
    "long_range": (5, 5, 10, 40, 40),
}


def calibration_weights(goal):
    if goal == "balanced":
        return dict.fromkeys(GUARDS, 25)
    rebound, settling, error, noise, margin = WEIGHTS[goal]
    # Calibration records tracking error but no settling time.
    return dict(zip(GUARDS, (error + settling, rebound, noise, margin), strict=True))


@dataclass(frozen=True)
class Observed:
    keys: tuple[tuple[str, int], ...]
    status: str
    score: float | None = None
    bounds: tuple[float, float] | None = None
    metrics: tuple[float, ...] = ()


def _problem(f, anchor, count, stats, expected):
    if not f.key[0] or count != 1:
        return "duplicate"
    if (
        not f.uid
        or f.uid != anchor.uid
        or not f.snapshot
        or f.snapshot != anchor.snapshot
        or f.poles != anchor.poles
    ):
        return "hardware"
    if any(
        not f.log.get(k) or f.log[k] != anchor.log.get(k)
        for k in ("firmware", "board", "nominal_hz")
    ):
        return "firmware"
    if not f.log.get("parameters"):
        return "incomplete"
    if not stats.count or stats.count != expected:
        return "stops"
    if any(
        x is None or not isfinite(x) or x < 0 for x in (*stats.metrics, stats.margin)
    ):
        return "missing"
    return ""


def contributions(values, reference, weights):
    """Signed score points in metric order. Higher motor margin is preferable."""
    return tuple(
        weight * ((ref - x) if i < 4 else (x - ref)) / (x + ref) if x + ref else 0.0
        for i, (x, ref, weight) in enumerate(
            zip(values, reference, weights, strict=True)
        )
    )


@dataclass(frozen=True)
class Breakdown:
    values: tuple[float, ...]
    points: tuple[float, ...]
    limits: tuple[float | None, ...]
    repeats: int

    @property
    def score(self):
        return round(sum(self.points), 2)


def explain(groups, active, paired, goal, selected):
    """Use only scored files on the same common stops as the ranking."""
    scored = [group for group in groups if group.score is not None]
    anchor = next((g for g in scored if active in g.keys), None)
    group = next((g for g in scored if selected in g.keys), None)
    if not anchor or not group:
        return None
    base, sample = paired[active], paired[selected]
    values = (*sample.metrics, sample.margin)
    points = contributions(values, (*base.metrics, base.margin), WEIGHTS[goal])
    # Never test a file against a distribution containing that file. Motor
    # headroom is a separate guard and has no AO decrease benchmark.
    repeats = len(anchor.keys) - 1
    limits = (None,) * 5
    if group is not anchor and repeats:
        _, spreads = summarize_files(active, {k: paired[k] for k in anchor.keys})
        limits = tuple(s.threshold(0) for s in spreads) + (None,)
    return Breakdown(values, points, limits, repeats)


def rank(flights, active, paired, goal) -> list[Observed]:
    """One vote per file on the same matched stops, conditional on a fixed anchor."""
    weights = WEIGHTS[goal]
    anchor = next(f for f in flights if f.key == active)
    base = paired[active]
    counts = Counter(f.key[0] for f in flights)
    anchor_issue = _problem(anchor, anchor, counts[active[0]], base, base.count)
    groups = defaultdict(list)
    result = []
    for f in sorted(flights, key=lambda flight: flight.key):
        issue = _problem(f, anchor, counts[f.key[0]], paired[f.key], base.count)
        if issue or anchor_issue:
            result.append(Observed((f.key,), issue or "anchor"))
        else:
            groups[configuration(f.log)].append(f.key)
    for keys in groups.values():
        values = [(*paired[k].metrics, paired[k].margin) for k in keys]
        metrics = tuple(median(column) for column in zip(*values, strict=True))
        if len(groups) < 2:
            result.append(Observed(tuple(keys), "single", metrics=metrics))
            continue
        scores = [
            (sum(contributions(v, (*base.metrics, base.margin), weights)),)
            for v in values
        ]
        estimate = medians(scores, 1)[0]
        assert estimate.median is not None
        if any(v[-1] == 0 for v in values) or base.margin == 0:
            status = "saturation"
        elif not estimate.bounds or base.count < 5:
            status = "low"
        else:
            status = "observed"
        result.append(
            Observed(
                tuple(keys), status, round(estimate.median, 2), estimate.bounds, metrics
            )
        )
    return sorted(result, key=lambda r: (r.score is None, -(r.score or 0), r.keys))


@dataclass(frozen=True)
class Candidate:
    value: int
    status: str
    criteria: dict[str, str]


def candidates(book: Book, protocol: Protocol) -> list[Candidate]:
    """Require complete replicated evidence. Never average away an adverse axis."""
    result = []
    priority = ("adverse", "missing", "uncertain", "above", "small", "within", "useful")
    for value in sorted(book.values("calibration") | book.values("validation")):
        summary = review(book, value)
        estimates = pair_intervals(book, value)
        statuses = defaultdict(list)
        for row in summary.rows:
            minimum = protocol.minimums[GUARDS.index(row.metric)]
            effect = evaluate(row, estimates, minimum, protocol.comparisons(book))
            statuses[row.metric].append(
                "adverse" if row.status == "adverse" else effect.status
            )
        criteria = {k: min(v, key=priority.index) for k, v in statuses.items()}
        status = min(criteria.values(), key=priority.index)
        if (
            status not in ("adverse", "missing", "uncertain")
            and "useful" in criteria.values()
        ):
            status = "useful"
        result.append(Candidate(value, status, criteria))
    return result


def ranked_candidates(items, goal):
    weights = calibration_weights(goal)
    scores = [
        (
            sum(weights[k] for k, v in item.criteria.items() if v == "useful")
            if item.status == "useful"
            else None,
            item,
        )
        for item in items
    ]
    return sorted(scores, key=lambda r: (r[0] is None, -(r[0] or 0), r[1].value))
