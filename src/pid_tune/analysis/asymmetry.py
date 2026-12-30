"""Within-flight comparison of mirrored Acro rotation stops."""

from dataclasses import dataclass, replace

import numpy as np

from pid_tune import i18n

from ..blackbox.settings import AXES
from .before_after import Result, aggregate, matched, ranked_edges, samples
from .witnesses import load


@dataclass(frozen=True)
class Directions:
    positive: int
    negative: int
    result: Result | None
    reason: str = ""

    def differences(self):
        """Median of paired positive minus negative responses, never impute."""
        if not self.result:
            return (None,) * 4
        return tuple(
            float(
                np.median(
                    [
                        getattr(a, field) - getattr(b, field)
                        for a, b in self.result.pairs
                    ]
                )
            )
            if values[0] is not None
            else None
            for field, values in zip(
                ("rebound", "settled", "error", "noise"),
                self.result.metrics,
                strict=True,
            )
        )


def analyze(cache, session, cancelled=lambda: False):
    pool = load(cache, session, cancelled)
    if pool.reason:
        raise ValueError(
            i18n.text(
                "You need a valid clock and free Acro stops. Check the setpoint and recorded passages."
            )
        )
    results = {}
    for axis in AXES:
        if cancelled():
            raise InterruptedError
        # The primary command in Inputs and the gyro in Sample are already
        # oriented by direction. Keep original identities for pair exclusions.
        positive, negative = (
            replace(
                pool,
                stops=tuple(
                    s
                    for s in pool.stops
                    if s.identity.axis == axis and s.identity.direction == direction
                ),
            )
            for direction in (1, -1)
        )
        edges = ranked_edges(cache, positive, negative, axis, cancelled, opposite=True)
        try:
            values = samples(cache, pool, axis, cancelled)
        except ValueError as exc:
            results[axis] = Directions(0, 0, None, str(exc))
            continue
        plus = sum(k.direction == 1 for k in values)
        minus = len(values) - plus
        pairs = matched(edges, values, values)
        if pairs:
            result = aggregate([(values[i], values[j]) for i, j in pairs.items()])
            results[axis] = Directions(plus, minus, result)
        else:
            reason = (
                i18n.text(
                    "Repeat rotations in both directions with a clear return to neutral."
                )
                if not plus or not minus
                else i18n.text(
                    "No comparable pair. Repeat maneuvers at similar speed, duration and throttle."
                )
            )
            results[axis] = Directions(plus, minus, None, reason)
    return results
