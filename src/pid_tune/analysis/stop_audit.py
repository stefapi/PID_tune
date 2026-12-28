"""Explain the existing one-to-one pairing using only pre-stop inputs."""

from dataclasses import dataclass, field

from .witnesses import Stop


@dataclass(frozen=True)
class StopDetail:
    side: int
    seconds: float
    peak: float
    duration: float
    gas: float | None
    reasons: tuple[str, ...]
    partner: float | None
    stop: Stop | None = field(default=None, repr=False, compare=False)


class StopAudit:
    def __init__(self):
        self.common = {}
        self.rows = ()

    def refused(self, origin, comparisons):
        """Keep only blockers shared by every non-excluded stop on this axis."""
        for comparison in comparisons:
            other = comparison.candidate
            if other.blocked or other.identity.axis != origin.identity.axis:
                continue
            for key in ((0, origin.identity), (1, other.identity)):
                if key not in self.common:
                    self.common[key] = set(comparison.refusals)
                else:
                    self.common[key].intersection_update(comparison.refusals)

    def finish(self, left, right, axis, edges, x, y, pairs):
        compatible = set()
        usable = set()
        for _, i, j in edges:
            compatible.update(((0, i), (1, j)))
            if i in x and j in y:
                usable.update(((0, i), (1, j)))
        rows = []
        reverse = {j: i for i, j in pairs.items()}
        for side, (pool, other, samples, selected) in enumerate(
            ((left, right, x, pairs), (right, left, y, reverse))
        ):
            for stop in pool.stops:
                key = stop.identity
                if key.axis != axis:
                    continue
                tag = (side, key)
                partner = None
                if stop.blocked:
                    reasons = ("excluded",)
                elif key in selected:
                    reasons = ()
                    partner = (selected[key].at_us - other.session["first_us"]) / 1e6
                elif tag not in compatible:
                    reasons = tuple(sorted(self.common.get(tag, {"no_partner"}))) or (
                        "mixed",
                    )
                elif key not in samples:
                    reasons = ("window",)
                elif tag not in usable:
                    reasons = ("other_window",)
                else:
                    reasons = ("taken",)
                rows.append(
                    StopDetail(
                        side,
                        (key.at_us - pool.session["first_us"]) / 1e6,
                        stop.peak * key.direction,
                        stop.duration_ms,
                        stop.gas_mean,
                        reasons,
                        partner,
                        stop,
                    )
                )
        self.rows = tuple(rows)
