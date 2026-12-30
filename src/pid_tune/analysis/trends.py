"""Descriptive stop metrics on whole sessions and a common active-flight subset."""

from dataclasses import dataclass

import numpy as np

from pid_tune import i18n

from ..storage.profiles import live_flights
from .before_after import matched, ranked_edges, samples
from .witnesses import load, source


@dataclass(frozen=True)
class Summary:
    count: int
    metrics: tuple
    reason: str = ""
    margin: float | None = None


def summarize(stops, reason=""):
    stops = list(stops)
    metrics = []
    for field in ("rebound", "settled", "error", "noise"):
        values = [getattr(s, field) for s in stops]
        # Never discard censored settling times or missing D channels.
        valid = values and all(v is not None and np.isfinite(v) for v in values)
        metrics.append(float(np.median(values)) if valid else None)
    margins = [s.margin for s in stops]
    valid = margins and all(m is not None and np.isfinite(m) for m in margins)
    return Summary(len(stops), tuple(metrics), reason, min(margins) if valid else None)


def common_support(active, matches):
    keys = [k for k in active if all(k in pairs for pairs in matches.values())]
    return keys


def trends(cache, sessions, axis, active, cancelled=lambda: False):
    flights = live_flights(cache, sessions)
    keys = [f.key for f in flights]
    if len(set(keys)) != len(keys) or len(keys) < 2 or active not in keys:
        raise ValueError(
            i18n.text(
                "Active flight is required and at least one separate flight is required."
            )
        )
    if not flights[0].uid or len({f.uid for f in flights}) != 1:
        raise ValueError(
            i18n.text("Match all flights to the same profile in My drones.")
        )
    by_key = {source(s): s for s in sessions}
    anchor = None
    data, matches, totals = {}, {}, {}
    for key in [active, *(k for k in keys if k != active)]:
        if cancelled():
            raise InterruptedError
        data[key] = {}
        if key != active:
            matches[key] = {}
        try:
            pool = load(cache, by_key[key], cancelled)
            if pool.reason:
                totals[key] = summarize(
                    [],
                    i18n.text("Clock, controls or stops Free Acro not available."),
                )
                continue
            if key == active:
                anchor = pool
            edges = (
                ranked_edges(cache, anchor, pool, axis, cancelled)
                if key != active and data[active]
                else []
            )
            data[key] = samples(cache, pool, axis, cancelled, margins=True)
            totals[key] = summarize(
                data[key].values(),
                "" if data[key] else i18n.text("No complete stop on this axis."),
            )
            if edges:
                matches[key] = matched(edges, data[active], data[key])
        except InterruptedError:
            raise
        except (OSError, ValueError, KeyError) as exc:
            totals[key] = summarize([], str(exc))
    common = common_support(data[active], matches)
    paired = {active: summarize(data[active][i] for i in common)}
    for key, pairs in matches.items():
        paired[key] = summarize(data[key][pairs[i]] for i in common)
    return totals, paired
