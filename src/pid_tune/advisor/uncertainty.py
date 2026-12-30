"""Exploratory percentile intervals. Each row is a whole file or a disjoint pair."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .gains import GUARDS
from .personal import ROLES, Book
from .repeatability import trial_groups

MIN_UNITS = 8
DRAWS = 10_000


@dataclass(frozen=True)
class Estimate:
    count: int
    median: float | None = None
    bounds: tuple[float, float] | None = None


def medians(rows: Sequence[tuple[float, ...]], width: int) -> tuple[Estimate, ...]:
    """Resample all coordinates together. Callers order units by file identity."""
    n = len(rows)
    if not n:
        return (Estimate(0),) * width
    data = np.asarray(rows, dtype=float)
    if data.shape != (n, width) or not np.isfinite(data).all():
        raise ValueError("Expected complete finite observations")
    centers = np.median(data, axis=0)
    if n < MIN_UNITS:
        return tuple(Estimate(n, float(m)) for m in centers)

    # Keep temporary arrays small even for multi-axis filter studies.
    rng = np.random.default_rng(11027)
    batch = max(1, min(1024, 250_000 // (n * width)))
    samples = np.empty((DRAWS, width))
    for start in range(0, DRAWS, batch):
        block = samples[start : start + batch]
        indices = rng.integers(n, size=(len(block), n))
        block[:] = np.median(data[indices], axis=1, overwrite_input=True)
    lo, hi = np.quantile(samples, (0.025, 0.975), axis=0, method="inverted_cdf")
    return tuple(
        Estimate(n, float(m), (float(a), float(b)) if a < b else None)
        for m, a, b in zip(centers, lo, hi, strict=True)
    )


def pair_intervals(book: Book, value: int | None):
    """Separate A/A magnitudes, signed calibration and held-out validation deltas."""
    coordinates = [(axis, metric) for axis in book.axes for metric in GUARDS]
    used = Counter(f["sha"] for e in book.entries for f in e["files"])
    used[book.reference.key[0]] += 1
    estimates = {}
    for role, group in zip(ROLES, trial_groups(book, value), strict=True):
        rows = []
        for entry in sorted(group, key=lambda e: tuple(f["sha"] for f in e["files"])):
            files = entry["files"]
            if len(files) != 2 or any(
                not f["sha"] or used[f["sha"]] != 1 for f in files
            ):
                continue
            deltas = tuple(
                entry["results"][axis]["deltas"][metric] for axis, metric in coordinates
            )
            rows.append(tuple(map(abs, deltas)) if role == "repeat" else deltas)
        estimates[role] = dict(
            zip(coordinates, medians(rows, len(coordinates)), strict=True)
        )
    return estimates


def rebound_interval(steps, paired) -> Estimate:
    """Conditional on the active flight's common maneuvers, excluding the anchor."""
    rows = [
        (paired[key].metrics[0],)
        for key, step in sorted(steps.items())
        if step.status == "repeat" and paired[key].count
    ]
    return medians(rows, 1)[0]
