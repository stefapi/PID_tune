"""Prioritize read-only checks independently of UI masks and raw observations."""

from collections import defaultdict
from graphlib import TopologicalSorter

from pid_tune import i18n

from ..blackbox.settings import AXES

PROFILE = "acro-inspections-v4"
ORDER = (
    "notches.rpm",
    "motors.low",
    "filters.attenuation",
    "filters.gyro",
    "pid.stop",
    "feedforward.attack",
    "transients.relax",
    "yaw.feel",
)
DEPENDENCIES = {
    "pid.stop": ("notches.rpm", "motors.low", "filters.attenuation", "filters.gyro"),
    "feedforward.attack": ("pid.stop",),
    "transients.relax": ("notches.rpm", "filters.attenuation"),
}
# Reject cycles in the static rule graph even when a flight has no evidence.
tuple(TopologicalSorter(DEPENDENCIES).static_order())
SHARED = {
    "gyro_lpf2_static_hz",
    "rpm_filter_harmonics",
    "motor_output_limit",
    "iterm_relax",
}


def identity(card):
    return card["rule_id"] + "/" + card["scope"]["axis"]


def group_controls(requests):
    """Expand explicit parameter footprints, coalesce duplicates, fail closed on conflicts."""
    owners = defaultdict(set)
    by_id = {}
    for r in requests:
        key = r["id"]
        if key in by_id or not r["targets"]:
            raise ValueError(i18n.text("Duplicated control or unknown scope"))
        by_id[key] = r
        for axis, parameter in r["targets"]:
            if axis not in AXES or not parameter:
                raise ValueError(i18n.text("Unknown parameter or axis"))
            owners[axis, parameter, r["regime"]].add(key)
    # A slider may overlap multiple direct checks. Resolve the entire connected
    # component before publishing anything, including transitive blockers.
    seen = set()
    result = []
    for key in sorted(by_id):
        if key in seen:
            continue
        pending = {key}
        members = set()
        targets = set()
        while pending:
            item = pending.pop()
            members.add(item)
            r = by_id[item]
            for axis, parameter in r["targets"]:
                targets.add((axis, parameter))
                pending.update(owners[axis, parameter, r["regime"]] - members)
        seen.update(members)
        intents = {by_id[k]["intent"] for k in members}
        reasons = {v for k in members for v in by_id[k]["blocked_by"]}
        if len(intents) > 1:
            reasons.add("conflict")
        evidence = {v for k in members for v in by_id[k]["evidence"]}
        result.append(
            {
                "targets": sorted(targets),
                "regime": by_id[key]["regime"],
                "intent": None if reasons else next(iter(intents)),
                "blocked_by": sorted(reasons),
                "sources": sorted(members),
                "evidence": sorted(evidence),
            }
        )
    return result


def shared_hits(c, other, passages):
    def hits(card):
        return {
            passages[k]["anchor"] for k in card["passage_ids"] if passages[k]["hit"]
        }

    return bool(hits(c) & hits(other))


def build(cards, passages, context=None):
    by_id = {identity(c): c for c in cards}
    if len(by_id) != len(cards):
        raise ValueError(i18n.text("Duplicated control"))
    checks = {}
    requests = []
    for key, c in by_id.items():
        rule = c["rule_id"]
        axis = c["scope"]["axis"]
        regime = c["scope"]["regime"]
        state = c["status"]
        if c.get("direction") is not None:
            raise ValueError(i18n.text("No validated direction"))
        blocked = []
        if state == "review":
            for parent in DEPENDENCIES.get(rule, ()):
                ref = parent + "/" + axis
                other = by_id.get(ref)
                if not other or other["status"] != "review":
                    continue
                if parent == "motors.low" and not shared_hits(c, other, passages):
                    continue
                blocked.append(ref)
            if (
                rule == "pid.stop"
                and (context or {}).get(axis, {}).get("peaks")
                and "notches.rpm/" + axis not in blocked
            ):
                blocked.append("mechanical/" + axis)
            if blocked:
                status = "blocked"
            elif rule == "yaw.feel":
                status = "optional"
            elif rule in ("notches.rpm", "motors.low"):
                status = "recommended"
            else:
                status = "confirm"
        elif state == "no_deviation":
            status = "clear"
        else:
            status = state
        target = c["parameters"][0]["key"]
        axes = list(AXES) if target in SHARED else [axis]
        checks[key] = {
            "status": status,
            "blocked_by": blocked,
            "axes": axes,
            "parameter": target,
            "action": "inspect"
            if status in ("recommended", "confirm", "optional")
            else None,
        }
        if state == "review":
            requests.append(
                {
                    "id": key,
                    "intent": "inspect",
                    "targets": [(a, p["key"]) for a in axes for p in c["parameters"]],
                    "regime": regime,
                    "blocked_by": blocked,
                    "evidence": c["evidence_ids"],
                }
            )

    controls = group_controls(requests)
    for control in controls:
        for source in control["sources"]:
            checks[source]["related"] = [k for k in control["sources"] if k != source]
            if control["blocked_by"]:
                checks[source].update(
                    status="blocked",
                    action=None,
                    blocked_by=sorted(
                        control["blocked_by"],
                        key=lambda k: (
                            ORDER.index(k.split("/")[0])
                            if k.split("/")[0] in ORDER
                            else -1
                        ),
                    ),
                )

    def priority(key):
        item = checks[key]
        c = by_id[key]
        return (
            (
                "recommended",
                "confirm",
                "optional",
                "blocked",
                "clear",
                "insufficient",
                "pending",
            ).index(item["status"]),
            ORDER.index(c["rule_id"]),
            -c["count"] / max(1, c["eligible"]),
            key,
        )

    order = sorted(checks, key=priority)
    first = next((k for k in order if checks[k]["action"]), None)
    return {
        "profile": PROFILE,
        "order": order,
        "checks": checks,
        "controls": controls,
        "first": first,
        "all_clear": bool(order)
        and all(c["status"] == "clear" for c in checks.values()),
    }
