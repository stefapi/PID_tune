"""Inspection priorities, control overlap and abstention."""

from copy import deepcopy
from graphlib import CycleError, TopologicalSorter

import pytest

from pid_tune.advisor.plan import DEPENDENCIES, build, group_controls


def card(rule, axis="pitch", status="review", ids=()):
    return {
        "rule_id": rule,
        "scope": {"axis": axis, "regime": "mixed"},
        "status": status,
        "parameters": [{"key": rule + "." + axis}],
        "passage_ids": ids,
        "count": 1,
        "eligible": 2,
        "evidence_ids": [rule + "/" + axis + "/measure"],
    }


def test_dependency_scope_and_order():
    cards = [
        card("pid.stop"),
        card("filters.attenuation"),
        card("notches.rpm"),
        card("pid.stop", "roll"),
        card("yaw.feel", "yaw"),
    ]
    initial = deepcopy(cards)
    plan = build(cards, {})
    assert cards == initial and plan == build(list(reversed(cards)), {})
    assert plan["first"] == "notches.rpm/pitch"
    checks = plan["checks"]
    assert checks["pid.stop/pitch"]["blocked_by"] == [
        "notches.rpm/pitch",
        "filters.attenuation/pitch",
    ]
    assert checks["pid.stop/pitch"]["action"] is None
    assert checks["pid.stop/roll"]["status"] == "confirm"
    assert checks["yaw.feel/yaw"]["status"] == "optional"
    with pytest.raises(CycleError):
        tuple(
            TopologicalSorter(
                {**DEPENDENCIES, "notches.rpm": ("pid.stop",)}
            ).static_order()
        )


def test_stop_requires_coincident_hit_and_mechanical_guard():
    cards = [card("pid.stop", ids=["reb"]), card("motors.low", ids=["motor"])]
    passages = {"reb": {"anchor": 2, "hit": True}, "motor": {"anchor": 4, "hit": True}}

    def blockers(context=None):
        return build(cards, passages, context)["checks"]["pid.stop/pitch"]["blocked_by"]

    assert not blockers()
    assert blockers({"pitch": {"peaks": [{"rule": "h0"}]}}) == ["mechanical/pitch"]
    passages["motor"]["anchor"] = 2
    assert blockers() == ["motors.low/pitch"]
    passages["motor"]["hit"] = False
    assert not blockers()


def test_shared_control_absorbs_direct_gain_and_its_blockers():
    def request(name, targets, blocked=(), intent="inspect"):
        return {
            "id": name,
            "targets": targets,
            "blocked_by": blocked,
            "intent": intent,
            "regime": "mixed",
            "evidence": ["same", name],
        }

    pitch = ("pitch", "pitchPID.P")
    roll = ("roll", "rollPID.P")
    slider = request("common", [pitch, roll])
    direct = request("direct", [pitch], ["mechanical/pitch"])
    (merged,) = group_controls([slider, direct])
    assert merged["intent"] is None and merged["blocked_by"] == ["mechanical/pitch"]
    assert merged["evidence"] == ["common", "direct", "same"]
    assert merged["targets"] == [pitch, roll]
    (conflict,) = group_controls(
        [slider, request("contrary", [roll], intent="opposite")]
    )
    assert conflict["intent"] is None and conflict["blocked_by"] == ["conflict"]
    with pytest.raises(ValueError):
        group_controls([request("unknown", [])])


def test_missing_or_pending_is_never_reassuring():
    clean = card("pid.stop", status="no_deviation")
    assert build([clean], {})["all_clear"]
    for state in ("pending", "insufficient"):
        plan = build([clean, card("filters.gyro", status=state)], {})
        assert not plan["all_clear"] and plan["first"] is None
    with pytest.raises(ValueError):
        build([dict(clean, direction="increase")], {})
