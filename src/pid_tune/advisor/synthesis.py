"""Reconcile qualified integer proposals across the whole configuration."""

from collections import defaultdict
from itertools import combinations

from ..blackbox.settings import AXES
from .gains import KEYS

PROFILE = "acro-synthesis-v1"
GAIN_AXES = {key.format(axis=a): a for a in AXES for key in KEYS.values()}


def merge(key, rows, axes):
    if not axes or not axes.issubset(AXES):
        return None, "unknown_scope"
    proposals = [r["proposal"] for r in rows]
    if any(
        not p or r.get("blocked_by") or r.get("reason") != "qualified"
        for r, p in zip(rows, proposals)
    ):
        return None, "blocked"
    first = proposals[0]
    covered = set()
    for row, p in zip(rows, proposals):
        scope = set(p["axes"])
        if (
            not scope
            or row.get("axis")
            and scope != {row["axis"]}
            or p["parameter"] != key
            or p["current"] != row["current"]
            or p["confidence"] != "validated_in_domain"
            or not p["evidence"]
            or not p["calibration"]
            or any(type(p[k]) is not int for k in ("lower", "upper", "current"))
            or p["lower"] > p["upper"]
            or not p["unit"]
            or any(
                p[k] != first[k]
                for k in (
                    "unit",
                    "current",
                    "direction",
                    "target",
                    "minimum_effect",
                    "tolerances",
                )
            )
            or not (
                p["direction"] == "increase"
                and p["lower"] > p["current"]
                or p["direction"] == "decrease"
                and p["upper"] < p["current"]
            )
        ):
            return None, "incompatible"
        ticks = defaultdict(set)
        for trial in p["evidence"]:
            if p["lower"] <= trial["value"] <= p["upper"]:
                ticks[trial["value"]].add(trial["validation"])
        if len(ticks) != p["upper"] - p["lower"] + 1 or any(
            parts != {False, True} for parts in ticks.values()
        ):
            return None, "unconfirmed"
        covered.update(scope)
    if covered != axes:
        return None, "incomplete_axes"
    lo = max(p["lower"] for p in proposals)
    hi = min(p["upper"] for p in proposals)
    if lo > hi:
        return None, "disjoint"
    current = first["current"]
    evidence = []
    for p in proposals:
        for trial in p["evidence"]:
            if lo <= trial["value"] <= hi and trial not in evidence:
                evidence.append(trial)
    return first | {
        "axes": [a for a in AXES if a in axes],
        "lower": lo,
        "upper": hi,
        "delta_lower": lo - current,
        "delta_upper": hi - current,
        "first_trial": lo if lo > current else hi,
        "evidence": evidence,
        "calibrations": list(dict.fromkeys(p["calibration"] for p in proposals)),
    }, None


def resolve(rows):
    """Update the report's local rows so rejected ranges never leak to detail views."""
    groups = defaultdict(list)
    for row in rows:
        if row.get("parameter"):
            groups[row["parameter"]].append(row)
    active = {k: g for k, g in groups.items() if any(r["proposal"] for r in g)}
    footprints = {}
    conflicts = {}
    accepted = {}
    for key, group in active.items():
        targets = {key}
        axes = {GAIN_AXES[key]} if key in GAIN_AXES else set(AXES)
        if any(r.get("slider") for r in group):
            scopes = [set(r.get("targets", ())) for r in group]
            targets = set.union(*scopes)
            if (
                not targets
                or not targets.issubset(GAIN_AXES)
                or any(t != targets for t in scopes)
            ):
                conflicts[key] = "unknown_scope"
                targets = set(GAIN_AXES)
            axes = {GAIN_AXES[t] for t in targets}
            if any(r.get("blocked_by") for t in targets for r in groups.get(t, ())):
                conflicts.setdefault(key, "blocked")
        footprints[key] = targets
        proposal, error = merge(key, group, axes)
        if error:
            conflicts.setdefault(key, error)
        else:
            accepted[key] = proposal
    for a, b in combinations(active, 2):
        if footprints[a] & footprints[b]:
            for key in (a, b):
                conflicts.setdefault(key, "overlap")
    for key, group in active.items():
        if key in conflicts:
            accepted.pop(key, None)
        for row in group:
            if row["proposal"]:
                row["proposal"] = accepted.get(key)
                if key in conflicts:
                    row["reason"] = "conflict"
    return {"profile": PROFILE, "proposals": accepted, "conflicts": conflicts}


def build(plan):
    return resolve(
        [
            *plan["gains"]["rows"],
            *plan["filters"]["stages"],
            *plan["filters"]["notches"],
            *plan["advanced"]["rows"],
            *plan.get("sliders", []),
        ]
    )
