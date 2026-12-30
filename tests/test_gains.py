"""Synthetic controlled trials exercise the contract, never the field registry."""

import json
from dataclasses import replace

import pytest

from pid_tune.advisor import gains
from pid_tune.advisor.rules import FIRMWARE
from pid_tune.blackbox.settings import AXES, resolve


def example(gain="D", ticks=(34, 35)):
    session = {
        "parameters": resolve(
            {"rollPID": "32,32,32", "ff_weight": "32,0,0", "d_max": "32,0,0"}, FIRMWARE
        ),
        "firmware": "fixture",
        "family": FIRMWARE,
        "sha256": "flight",
        "capabilities": {"clock_valid": True},
        "free_flight_ranges": [[0, 100]],
    }
    key = gains.KEYS[gain].format(axis="roll")
    target = gains.TARGET[gain]
    metrics = sorted({*gains.GUARDS, target})
    readings = {
        k: {"value": 3, "reference": "frames", "count": 4, "eligible": 4}
        for k in metrics
    }
    trials = tuple(
        gains.Trial(
            f"a-{v}-{test}",
            f"b-{v}-{test}",
            (key,),
            v,
            {k: -2 if k == target else 0 for k in metrics},
            test,
        )
        for v in ticks
        for test in (False, True)
    )
    calibration = gains.Calibration(
        "fixture",
        gains.configuration(session),
        key,
        {k: (1, 4) for k in metrics},
        1,
        {k: 0.1 for k in metrics if k != target},
        1,
        80,
        trials,
    )
    context = {
        "roll": {"gains": {"readings": readings, "limits": {k: [] for k in "PIDF"}}}
    }
    checks = {
        r + "/" + a: {"status": "clear"}
        for r in (
            "notches.rpm",
            "motors.low",
            "filters.attenuation",
            "filters.gyro",
            "pid.stop",
        )
        for a in AXES
    }
    return calibration, session, context, checks


@pytest.mark.parametrize("gain", gains.KEYS)
def test_independent_ticks_and_context(monkeypatch, gain):
    cal, s, c, checks = example(gain)

    def row():
        report = json.loads(json.dumps(gains.decisions(s, c, checks), allow_nan=False))
        assert len(report["rows"]) == 15
        return next(r for r in report["rows"] if r["gain"] == gain)

    assert row()["reason"] == "no_calibration"
    monkeypatch.setattr(gains, "QUALIFIED", (cal,))
    p = row()["proposal"]
    assert (
        p["lower"],
        p["upper"],
        p["first_trial"],
        p["delta_lower"],
        p["delta_upper"],
    ) == (34, 35, 34, 2, 3)
    assert len(p["evidence"]) == 4
    checks["notches.rpm/roll"]["status"] = "recommended"
    assert row()["proposal"] is None and row()["reason"] == "blocked"
    checks["notches.rpm/roll"]["status"] = "clear"
    s["firmware"] = "other"
    assert row()["proposal"] is None
    s["firmware"] = "fixture"
    s["sha256"] = cal.trials[0].before
    assert row()["proposal"] is None
    s["sha256"] = "flight"
    c["roll"]["gains"]["readings"]["d_power"]["value"] = 9
    assert row()["proposal"] is None


@pytest.mark.parametrize("ticks", [(30, 31), (31,), (30, 33), (33, 35)])
def test_range_presentation(monkeypatch, ticks):
    cal, s, c, checks = example(ticks=ticks)
    monkeypatch.setattr(gains, "QUALIFIED", (cal,))
    row = gains.decisions(s, c, checks)["rows"][2]
    if ticks[-1] > 32:
        assert row["proposal"] is None
        return
    assert row["proposal"]["first_trial"] == 31
    pytest.importorskip("PySide6")
    from pid_tune.desktop.gains import cells

    expected = ["30 to 31", "-2 to -1"] if len(ticks) > 1 else ["31", "-1"]
    assert cells(row)[3:7] == ["Decrease", *expected, "31"]


def test_reject_confounders_noise_and_motor_cost(monkeypatch):
    cal, s, c, checks = example(ticks=(34,))
    a, b = cal.trials
    for trials in (
        (a,),
        (a, a),
        (a, replace(b, changed=("rollPID.D", "rollPID.P"))),
        *(
            (a, replace(b, deltas={**b.deltas, key: value}))
            for key, value in (
                ("margin_percent", -1),
                ("rebound", 0),
                ("error_rms", 1),
                ("d_power", 1),
                ("d_power", float("nan")),
            )
        ),
    ):
        monkeypatch.setattr(gains, "QUALIFIED", (replace(cal, trials=trials),))
        assert gains.decisions(s, c, checks)["rows"][2]["proposal"] is None


def candidate(monkeypatch, key, axis, ticks):
    cal, s, c, checks = example("P", ticks)
    monkeypatch.setattr(gains, "QUALIFIED", (cal,))
    row = gains.decisions(s, c, checks)["rows"][0]
    row.update(axis=axis, parameter=key)
    row["proposal"].update(parameter=key, axes=[axis])
    return row


def test_common_ticks_and_refusals(monkeypatch):
    from pid_tune.advisor.synthesis import resolve

    key = "shared"

    def rows():
        return [
            candidate(monkeypatch, key, a, values)
            for a, values in zip(AXES, [(30, 31), (29, 30), (30,)])
        ]

    p = resolve(rows())["proposals"][key]
    assert p["first_trial"] == p["lower"] == p["upper"] == 30
    assert p["delta_lower"] == p["delta_upper"] == -2 and len(p["evidence"]) == 2
    assert resolve(rows()[:2])["conflicts"][key] == "incomplete_axes"
    for ticks, reason in [((28,), "disjoint"), ((33,), "incompatible")]:
        group = rows()
        group[2] = candidate(monkeypatch, key, "yaw", ticks)
        assert resolve(group)["conflicts"][key] == reason
        assert all(not r["proposal"] for r in group)
    group = rows()
    group[0]["proposal"]["evidence"].pop()
    assert resolve(group)["conflicts"][key] == "unconfirmed"


def test_slider_conflicts(monkeypatch):
    from pid_tune.advisor.synthesis import resolve

    targets = ["rollPID.P", "pitchPID.P"]

    def slider():
        return [
            candidate(monkeypatch, "slider", axis, (34,))
            | {"slider": True, "targets": targets}
            for axis in AXES[:2]
        ]

    assert resolve(slider())["proposals"]["slider"]["first_trial"] == 34
    rows = [
        *slider(),
        candidate(monkeypatch, targets[0], "roll", (34,)),
        candidate(monkeypatch, "yawPID.P", "yaw", (34,)),
    ]
    result = resolve(rows)
    assert set(result["proposals"]) == {"yawPID.P"}
    assert set(result["conflicts"]) == {"slider", targets[0]}
    rows = slider()
    rows[0]["targets"] = []
    assert resolve(rows)["conflicts"]["slider"] == "unknown_scope"
    assert (
        resolve(
            [
                *slider(),
                {
                    "parameter": targets[0],
                    "proposal": None,
                    "blocked_by": ["mechanical/roll"],
                },
            ]
        )["conflicts"]["slider"]
        == "blocked"
    )


def test_low_confidence_alternatives_stay_out_of_qualified_trials():
    from pid_tune.advisor import hypotheses, synthesis

    _, session, context, checks = example("I")
    checks["transients.relax/roll"] = {"status": "blocked"}
    checks["pid.stop/roll"] = {"status": "blocked"}
    context["roll"]["gains"]["readings"]["i_delta"] = {"value": 4, "count": 3}
    context["roll"]["peaks"] = [{"frequency_hz": 230, "prominence_db": 8}]

    def run():
        plan = {
            "checks": checks,
            "gains": gains.decisions(session, context, checks),
            "filters": {"stages": [], "notches": []},
            "advanced": {"rows": []},
        }
        plan["synthesis"] = synthesis.build(plan)
        hypotheses.suggest(session, context, plan)
        assert not synthesis.build(plan)["proposals"]
        return {
            r["gain"]: r["hypothesis"]
            for r in plan["gains"]["rows"]
            if "hypothesis" in r
        }

    low = run()
    assert set(low) == {"P", "I"}
    assert low["P"]["value"] == 31 and low["I"]["confidence"] == "low"
    checks["pid.stop/roll"]["status"] = "clear"
    assert set(run()) == {"I", "D"}
    context["roll"]["peaks"] = []
    assert set(run()) == {"I"}
    session["capabilities"]["clock_valid"] = False
    assert not run()
