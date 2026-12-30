"""Descriptive comparisons of file pairs. No inference or tuning authority."""

from dataclasses import dataclass, replace
from math import isfinite

from pid_tune import i18n

from .gains import GUARDS, KEYS, TARGET
from .personal import ROLES, Book


@dataclass(frozen=True)
class Comparison:
    axis: str
    metric: str
    primary: bool
    spread: float | None
    calibration: tuple[float, ...]
    validation: tuple[float, ...]
    status: str


@dataclass(frozen=True)
class Review:
    counts: tuple[int, ...]
    rows: tuple[Comparison, ...]
    status: str


def classify(spread, calibration, validation, metric):
    if spread is None:
        return "missing"
    sign = 1 if metric == "margin_percent" else -1
    gains = [sign * d for d in calibration + validation]
    if any(g < -spread for g in gains):
        return "adverse"
    if not calibration or not validation:
        return "missing"
    if min(gains) > spread:
        return "repeated"
    return "mixed" if max(gains) > spread else "within"


def trial_groups(book: Book, value: int | None):
    return [
        [
            e
            for e in book.entries
            if e["role"] == role and (role == "repeat" or e["value"] == value)
        ]
        for role in ROLES
    ]


def review(book: Book, value: int | None) -> Review:
    target = (
        "d_power"
        if book.key.endswith("_static_hz")
        else next(
            TARGET[k]
            for k in ("P", "D", "D Max")
            if KEYS[k].format(axis=book.axes[0]) == book.key
        )
    )
    groups = trial_groups(book, value)
    rows = []
    for axis in book.axes:
        for metric in sorted(GUARDS, key=lambda k: k != target):
            aa, ab, check = (
                tuple(e["results"][axis]["deltas"][metric] for e in group)
                for group in groups
            )
            if not all(isfinite(d) for d in aa + ab + check):
                raise ValueError(i18n.text("Unfinished calibration measurement."))
            spread = max(map(abs, aa), default=None)
            rows.append(
                Comparison(
                    axis,
                    metric,
                    metric == target,
                    spread,
                    ab,
                    check,
                    classify(spread, ab, check, metric),
                )
            )
    counts = tuple(map(len, groups))
    if any(r.status == "adverse" for r in rows):
        status = "adverse"
    elif not all(counts):
        status = "missing"
    elif all(r.status == "repeated" for r in rows if r.primary):
        status = "repeated"
    else:
        status = "uncertain"
    return Review(counts, tuple(rows), status)


@dataclass(frozen=True)
class Omission:
    entry: dict
    status: str
    changes: tuple[Comparison, ...]
    unsupported: bool


def sensitivity(book: Book, value: int | None) -> tuple[Omission, ...]:
    """Remove whole independent pairs across all axes, never individual gestures."""
    entries = tuple(
        e for e in book.entries if e["role"] == "repeat" or e["value"] == value
    )
    baseline = review(book, value)
    if not all(baseline.counts):
        return ()
    trials = []
    for i, entry in enumerate(entries):
        subset = replace(book, entries=entries[:i] + entries[i + 1 :])
        result = review(subset, value)
        unsupported = not all(result.counts)
        changes = tuple(
            after
            for before, after in zip(baseline.rows, result.rows, strict=True)
            if before.status != after.status and after.status != "missing"
        )
        trials.append(Omission(entry, result.status, changes, unsupported))
    return tuple(trials)


@dataclass(frozen=True)
class FollowUp:
    action: str
    missing: tuple[int, ...]
    alert: Comparison | None = None


def follow_up(result: Review, trials: tuple[Omission, ...]) -> FollowUp:
    """Prioritize observed harm, then missing roles, then independent replication."""
    missing = tuple(max(0, 2 - n) for n in result.counts)
    for row in result.rows:
        if row.status == "adverse":
            return FollowUp("inspect", missing, row)
    for trial in trials:
        for row in trial.changes:
            if row.status == "adverse":
                return FollowUp("fragile", missing, row)
    for required in (1, 2):
        for role, count in zip(ROLES, result.counts, strict=True):
            if count < required:
                return FollowUp(role, missing)
    if any(t.status != result.status for t in trials):
        return FollowUp("influence", missing)
    return FollowUp("complete", missing)
