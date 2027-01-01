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


def exploratory(gain):
    _, session, context, checks = example(gain)
    session["parameters"] = resolve(
        {"rollPID": "32,32,78", "ff_weight": "80,0,0", "d_max": "80,0,0"}, FIRMWARE
    )
    checks["feedforward.attack/roll"] = {"status": "confirm"}
    checks["transients.relax/roll"] = {"status": "clear"}
    readings = context["roll"]["gains"]["readings"]
    readings["margin_percent"]["value"] = 20
    for key in ("d_peak", "f_peak"):
        readings[key] = dict(readings["margin_percent"])
    return session, context, checks


def explore(session, context, checks):
    from pid_tune.advisor.hypotheses import suggest

    plan = {
        "gains": gains.decisions(session, context, checks),
        "checks": checks,
        "synthesis": {"conflicts": [], "proposals": []},
        "filters": {"stages": []},
    }
    suggest(session, context, plan)
    assert not plan["synthesis"]["proposals"]
    assert not any(row["proposal"] for row in plan["gains"]["rows"])
    return json.loads(json.dumps(plan, allow_nan=False))


def held_inputs(error, fault=None):
    import numpy as np

    from pid_tune.analysis.contributions import contributions
    from pid_tune.analysis.evidence import evidence
    from pid_tune.analysis.explorer import Traces
    from pid_tune.analysis.navigation import Selection
    from pid_tune.analysis.tracking import AxisResult

    time = np.arange(600) * 1000
    target, gyro, other, f = np.zeros((4, 600))
    margin = np.full(600, 20.0)
    pairs = np.ones(599, dtype=bool)
    for i, a in enumerate((20, 150, 280, 410)):
        sign = 1 if i % 2 or fault == "one_way" else -1
        target[a : a + 60] = sign * 120
        gyro[a : a + 60] = sign * (120 - error)
        f[a] = sign * 15
    if fault == "saturation":
        margin[35] = 0
    if fault == "cross":
        other[35] = 80
    if fault == "gap":
        pairs[35] = False
    if fault == "ramp":
        target[35] *= 2
    if fault == "inactive":
        f[:] = 0
    if fault == "opposite":
        f *= -1
    if fault == "low":
        margin[35] = 9
    detail = contributions(
        time,
        0,
        target,
        gyro,
        pairs,
        {"F": f},
        dict.fromkeys(("pitch", "yaw"), (other, other)),
        1000,
        80,
        margin=margin,
    )
    data = object.__new__(Traces)
    data.x = data.time = time
    data.by_time = True
    data.session = dict(
        exploratory("Feedforward")[0],
        file="flight",
        offset=0,
        index=1,
        fields={k: {"unit": "raw"} for k in ("setpoint[0]", "gyroADC[0]", "axisF[0]")},
        free_flight_ranges=[[0, 600]],
        capabilities={"conversions": {}},
    )
    items = evidence(
        data.session,
        "roll",
        0,
        time,
        0,
        pairs,
        target - gyro,
        1.0,
        detail,
        None,
        None,
        {"F": f},
    )
    result = AxisResult("roll", None, evidence=items, contributions=detail)
    facts = gains.measurements(data, result, [])
    if fault is None:
        assert facts["limits"]["F"] == []
        assert Selection.decode(facts["attacks"]["reference"], data).pins == (20,)
    return facts


@pytest.mark.parametrize("error, delta", [(10, 2), (-10, -2)])
def test_oriented_feedforward(error, delta):
    s, c, checks = exploratory("Feedforward")
    c["roll"]["gains"].update(attacks=held_inputs(error)["attacks"])
    plan = explore(s, c, checks)
    row = plan["gains"]["rows"][4]
    h = row["hypothesis"]
    assert h["evidence"]["support"] == 4 and h["evidence"]["error_dps"] == error
    assert h["delta"] == delta
    assert (h["lower"], h["upper"]) == ((81, 82) if delta > 0 else (78, 79))
    checks["motors.low/roll"]["status"] = "recommended"
    assert ("hypothesis" in explore(s, c, checks)["gains"]["rows"][4]) == (delta < 0)


@pytest.mark.parametrize(
    "fault",
    [
        "gap",
        "saturation",
        "one_way",
        "inactive",
        "opposite",
        "cross",
        "ramp",
        "low",
        "neutral",
    ],
)
def test_no_feedforward_on_ambiguous_inputs(fault):
    s, c, checks = exploratory("Feedforward")
    c["roll"]["gains"]["attacks"] = held_inputs(
        5 if fault == "neutral" else 10, fault
    ).get("attacks")
    assert "hypothesis" not in explore(s, c, checks)["gains"]["rows"][4]


def test_dynamic_ceiling_and_incomplete_stops():
    s, c, checks = exploratory("D Max")
    c["roll"]["peaks"] = [{"frequency_hz": 180}]
    row = explore(s, c, checks)["gains"]["rows"][3]
    assert row["hypothesis"]["value"] == 79
    c["roll"]["gains"]["readings"]["d_peak"]["count"] = 2
    assert "hypothesis" not in explore(s, c, checks)["gains"]["rows"][3]
    c["roll"]["gains"]["readings"]["d_peak"]["count"] = 4
    for ceiling in (0, 78, 79):
        s["parameters"] = resolve(
            {"rollPID": "32,32,78", "d_max": f"{ceiling},0,0"}, FIRMWARE
        )
        assert "hypothesis" not in explore(s, c, checks)["gains"]["rows"][3]


def test_feedforward_guided_and_expert():
    pytest.importorskip("PySide6.QtWidgets")
    from pid_tune.desktop import setting_rows
    from pid_tune.desktop.gains import cells

    s, c, checks = exploratory("Feedforward")
    c["roll"]["gains"]["attacks"] = held_inputs(10)["attacks"]
    plan = explore(s, c, checks)
    row = plan["gains"]["rows"][4]
    assert cells(row)[3:7] == ["Increase", "81 to 82", "+2", "82"]
    guided = list(setting_rows.gains(s, plan, "roll"))[4]
    assert guided.target == "82" and "81–82" in guided.why and "4/4" in guided.why
    row["hypothesis"]["upper"] = 100
    assert list(setting_rows.gains(s, plan, "roll"))[4].target == "—"


def test_dynamic_ceiling_display_tracks_base_gain():
    pytest.importorskip("PySide6.QtWidgets")
    from pid_tune.desktop.setting_rows import gains as display

    s, c, checks = exploratory("D Max")
    c["roll"]["peaks"] = [{"frequency_hz": 180}]
    plan = explore(s, c, checks)
    row = list(display(s, plan, "roll"))[3]
    assert row.target == "79" and row.blockers and "4 stops" in row.why
    s["parameters"] = resolve({"rollPID": "32,32,79", "d_max": "80,0,0"}, FIRMWARE)
    assert list(display(s, plan, "roll"))[3].target == "—"


def test_recompute_drops_conflicting_hypotheses():
    from pid_tune.advisor.hypotheses import suggest

    s, c, checks = exploratory("Feedforward")
    c["roll"]["gains"]["attacks"] = held_inputs(10)["attacks"]
    plan = explore(s, c, checks)
    row = plan["gains"]["rows"][4]
    assert "hypothesis" in row
    plan["synthesis"]["conflicts"] = ["roll"]
    suggest(s, c, plan)
    assert "hypothesis" not in row


@pytest.mark.parametrize(
    ("gyro", "advance", "paired", "margin", "source", "allowed"),
    [
        (0, 35, 3, 10, "setpoint", True),
        (0, 35, 2, 10, "setpoint", False),
        (0, 35, 4, 0, "setpoint", False),
        (0, 0, 4, 10, "off", False),
        (12, 0, 0, 10, "gyro", True),
        (12, 35, 0, 10, "both", True),
        (None, 35, 3, 10, "unknown", False),
        (101, 35, 3, 10, "unknown", False),
        (0, 201, 3, 10, "unknown", False),
    ],
)
def test_tryp_dynamic_d_paths(gyro, advance, paired, margin, source, allowed):
    from pid_tune.blackbox.firmware import TRYP, TRYP_REVISION

    s, c, checks = exploratory("D Max")
    headers = {
        "rollPID": "45,80,30,40,120",
        "pitchPID": "47,84,34,46,125",
        "yawPID": "45,80,0,0,120",
        "looptime": "125",
        "pid_process_denom": "1",
        "blackbox_high_resolution": "0",
        "d_max_advance": str(advance),
    }
    if gyro is not None:
        headers["d_max_gain"] = str(gyro)
    s.update(firmware=TRYP_REVISION, family=TRYP, parameters=resolve(headers, TRYP))
    c["roll"]["peaks"] = [{"frequency_hz": 180}]
    facts = c["roll"]["gains"]
    facts["d_max_stops"] = paired
    facts["readings"]["margin_percent"]["value"] = margin
    row = explore(s, c, checks)["gains"]["rows"][3]
    assert row["dynamic_d"]["source"] == source
    assert row["dynamic_d"]["activation_measured"] is False
    assert ("hypothesis" in row) == allowed
    if allowed:
        assert row["hypothesis"]["value"] == 39
        assert row["hypothesis"]["confidence"] == "low"
