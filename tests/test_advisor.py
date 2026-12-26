"""T21 and T22: inspection and explicit abstention for every F18 family."""

from dataclasses import asdict, replace

import pytest

from pid_tune.advisor.rules import FIRMWARE, RULES, UNITS, Observation, Proof, evaluate
from pid_tune.blackbox.settings import resolve

SETTINGS = resolve(
    {
        "rpm_filter_harmonics": "3",
        "motor_poles": "14",
        "dshot_bidir": "1",
        "motor_output_limit": "100",
        "gyro_lpf2_static_hz": "600",
        "yawPID": "40,20,0",
        "ff_weight": "0,0,40",
        "iterm_relax": "1",
        "rates": "70,70,60",
        "rc_expo": "5,5,0",
    },
    FIRMWARE,
)


def observation(rule):
    return Observation(
        1,
        2,
        "cases",
        tuple(
            Proof(key, 7.0, UNITS[key], "selection", "test")
            for key in (rule.target_metric, rule.guard_metric)
        ),
    )


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.rule_id)
def test_validation_contract(rule):
    def run(o, settings=SETTINGS, family=FIRMWARE):
        return evaluate(rule, "yaw", family, settings, o, "preserve")

    o = observation(rule)
    c = run(o)
    assert c.action == "inspect" and c.direction is None and c.status == "review"
    assert c.rule_version and c.limits and len(c.evidence_ids) == 2
    assert set(asdict(c)) == {
        "rule_id",
        "rule_version",
        "scope",
        "status",
        "reason",
        "parameters",
        "evidence_ids",
        "count",
        "eligible",
        "basis",
        "limits",
        "observation_confidence",
        "action_confidence",
        "action",
        "direction",
    }
    assert run(None).status == "pending"
    assert run(o, {}).reason.startswith("missing:")
    assert run(o, family="unknown").reason == "unknown_firmware"
    assert run(o, family="3.1.x").reason == "unsupported_firmware"
    for missing in (Observation(), replace(o, proofs=o.proofs[:1])):
        declined = run(missing)
        assert declined.status == "insufficient" and declined.action is None
    with pytest.raises(ValueError):
        replace(c, direction="increase")
    with pytest.raises(ValueError):
        replace(c, action="write")
    with pytest.raises(ValueError):
        run(replace(o, proofs=(replace(o.proofs[0], unit="wrong"),)))
    with pytest.raises(ValueError):
        run(replace(o, proofs=(replace(o.proofs[0], value=float("nan")),)))


def test_scoped_abstention_and_zero():
    rules = {r.rule_id: r for r in RULES}
    pid = rules["pid.stop"]
    o = replace(observation(pid), count=0, clean=True)
    assert evaluate(pid, "yaw", FIRMWARE, SETTINGS, o).status == "no_deviation"
    assert (
        evaluate(pid, "yaw", FIRMWARE, SETTINGS, replace(o, eligible=1)).status
        == "insufficient"
    )
    f = rules["feedforward.attack"]
    assert (
        evaluate(f, "roll", FIRMWARE, SETTINGS, observation(f)).reason
        == "disabled:ff_weight.roll"
    )
    y = rules["yaw.feel"]
    assert (
        evaluate(y, "yaw", FIRMWARE, SETTINGS, observation(y)).reason
        == "pilot_objective_required"
    )
    assert (
        evaluate(y, "yaw", FIRMWARE, SETTINGS, observation(y), "progressive")
        .parameters[-1]
        .state
        == "zero"
    )
    for state in ("ambiguous", "invalid", "unsupported"):
        p = SETTINGS | {"yawPID": SETTINGS["yawPID"] | {"state": state}}
        assert evaluate(pid, "yaw", FIRMWARE, p, o).reason == state + ":yawPID.P"


def test_feedforward_uses_error_of_same_attack():
    import numpy as np

    from pid_tune.advisor.observations import tracking_input
    from pid_tune.analysis.contributions import contributions
    from pid_tune.analysis.evidence import evidence
    from pid_tune.analysis.explorer import Traces
    from pid_tune.analysis.navigation import Selection
    from pid_tune.analysis.tracking import AxisResult

    time = np.arange(500) * 1000
    data = object.__new__(Traces)
    data.x = data.time = time
    data.by_time = True
    data.session = {
        "sha256": "test",
        "file": "flight",
        "offset": 0,
        "index": 1,
        "fields": {
            k: {"unit": "raw"} for k in ("setpoint[2]", "gyroADC[2]", "axisF[2]")
        },
        "free_flight_ranges": [(0, 500)],
        "capabilities": {"conversions": {}},
        "parameters": SETTINGS,
    }
    x = np.zeros(500)
    x[20:120] = 150
    x[220:320] = 150
    y = x.copy()
    y[20] -= 10
    y[220] -= 40
    f = np.zeros_like(x)
    f[20] = 50
    f[220] = 10
    pairs = np.ones(len(time) - 1, dtype=bool)
    terms = {"F": f}
    detail = contributions(time, 0, x, y, pairs, terms, {}, 1000, 40)
    evidence_items = evidence(
        data.session, "yaw", 2, time, 0, pairs, x - y, 1.0, detail, None, None, terms
    )
    result = AxisResult("yaw", None, contributions=detail, evidence=evidence_items)
    o = tracking_input(data, result)
    assert [p.value for p in o.proofs] == [50.0, 5.0]
    assert o.count == o.eligible == 2
    assert all(Selection.decode(p.reference, data).pins == (20,) for p in o.proofs)
    rule = next(r for r in RULES if r.rule_id == "feedforward.attack")
    assert evaluate(rule, "yaw", FIRMWARE, SETTINGS, o).action == "inspect"


def test_local_poles_change_only_dependent_revisions(tmp_path, monkeypatch):
    from pid_tune import advisor
    from pid_tune.storage import profiles

    s = {
        "sha256": "a" * 64,
        "offset": 0,
        "family": FIRMWARE,
        "parameters": SETTINGS,
        "capabilities": {"clock_valid": True},
        "free_flight_ranges": [[0, 50]],
        "frames": 50,
    }
    profiles.register(tmp_path, [s])
    monkeypatch.setattr(advisor, "snapshot", lambda *args: ({}, 0, {}, {}))

    def cards():
        return advisor.analyze_session(tmp_path, s)["cards"]

    before = cards()
    profiles.correct(tmp_path, profiles.live_flights(tmp_path, [s])[0], 12)
    for old, new in zip(before, cards(), strict=True):
        if new["rule_id"] == "notches.rpm":
            assert new["rpm_context"] == {"source": "correction", "poles": 12}
            assert old["revision"] != new["revision"]
            assert old["parameters"] == new["parameters"]
        else:
            assert old == new
    profiles.correct(tmp_path, profiles.live_flights(tmp_path, [s])[0], None)
    assert cards() == before
