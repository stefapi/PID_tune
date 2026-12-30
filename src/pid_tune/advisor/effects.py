"""Exploratory effect sizes for personal trials. Never authorizes a setting."""

import json
from dataclasses import dataclass
from math import comb, isfinite

from pid_tune import i18n

from ..storage.profiles import database
from .gains import GUARDS
from .personal import Book
from .repeatability import Comparison
from .uncertainty import Estimate


@dataclass(frozen=True)
class Protocol:
    minimums: tuple[float, ...]
    locked: bool
    tested: frozenset[int] = frozenset()

    def comparisons(self, book: Book) -> int:
        values = self.tested | book.values("calibration") | book.values("validation")
        return len(GUARDS) * len(book.axes) * max(1, len(values))


def _read(db, scope):
    db.execute("""CREATE TABLE IF NOT EXISTS personal_effects(
        scope TEXT PRIMARY KEY, minimums TEXT NOT NULL)""")
    record = db.execute(
        "SELECT minimums FROM personal_effects WHERE scope=?", (scope,)
    ).fetchone()
    values = json.loads(record[0]) if record else {}
    # Even a subsequently excluded validation must keep the original lock.
    locked = False
    tested = set()
    for (evidence,) in db.execute(
        "SELECT evidence FROM personal_trials WHERE scope=?", (scope,)
    ):
        entry = json.loads(evidence)
        if entry["role"] != "repeat":
            tested.add(entry["value"])
        if entry["role"] == "validation":
            locked = True
    return Protocol(
        tuple(values.get(k, 0.0) for k in GUARDS), locked, frozenset(tested)
    )


def protocol(cache, book: Book) -> Protocol:
    with database(cache) as db:
        return _read(db, book.scope)


def save_minimums(
    cache, book: Book, previous: Protocol, values: tuple[float, ...]
) -> Protocol:
    if len(values) != len(GUARDS) or not all(isfinite(x) and x >= 0 for x in values):
        raise ValueError(i18n.text("Incompatible measures."))
    with database(cache) as db:
        current = _read(db, book.scope)
        if current.locked or current != previous:
            raise ValueError(i18n.text("The record has changed. Reopen the wizard."))
        db.execute(
            "INSERT OR REPLACE INTO personal_effects VALUES(?, ?)",
            (
                book.scope,
                json.dumps(dict(zip(GUARDS, values, strict=True)), allow_nan=False),
            ),
        )
    return Protocol(values, False, current.tested)


@dataclass(frozen=True)
class Effect:
    status: str
    noise: float | None = None
    limit: float | None = None
    adjusted_p: float | None = None


def sign_probability(successes: int, n: int, comparisons: int) -> float:
    """Bonferroni upper tail for strict improvements beyond the benchmark."""
    if 2 * successes <= n:
        return 1.0
    tail = sum(comb(n, k) for k in range(n - successes + 1))
    return min(1.0, (comparisons * tail) / (1 << n))


def evaluate(
    row: Comparison,
    estimates: dict[str, dict[tuple[str, str], Estimate]],
    minimum: float,
    comparisons: int,
) -> Effect:
    """Positive oriented effects mean better performance, including motor margin."""
    key = row.axis, row.metric
    repeat = estimates["repeat"][key]
    cal = estimates["calibration"][key]
    val = estimates["validation"][key]
    if repeat.bounds is None:
        return Effect("missing")
    noise = repeat.bounds[1]
    limit = max(noise, minimum)
    if (
        not cal.bounds
        or not val.bounds
        or (len(row.validation) != val.count or len(row.calibration) != cal.count)
    ):
        return Effect("missing", noise, limit)

    direction = 1 if row.metric == "margin_percent" else -1
    cmin, cmax = sorted(direction * v for v in cal.bounds)
    vmin, vmax = sorted(direction * v for v in val.bounds)
    successes = sum(direction * v > limit for v in row.validation)
    p = sign_probability(successes, val.count, comparisons)
    # A high minimum gain must never conceal degradation.
    if cmax < -noise or vmax < -noise:
        status = "adverse"
    elif min(cmin, vmin) > limit and p <= 0.05:
        status = "useful" if minimum else "above"
    elif min(cmin, vmin) >= -noise and max(cmax, vmax) <= noise:
        status = "within"
    elif min(cmin, vmin) > noise and max(cmax, vmax) <= minimum:
        status = "small"
    else:
        status = "uncertain"
    return Effect(status, noise, limit, p)
