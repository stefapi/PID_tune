"""Experimental ranges require reviewed data, never just a matching header."""

from dataclasses import replace

import pytest

from pid_tune.advisor import filters, gains, multivol, synthesis
from pid_tune.analysis.before_after import GRID, Sample, aggregate
from pid_tune.blackbox.settings import AXES, resolve
from pid_tune.storage.profiles import Flight, Hardware

CUT = "dterm_lpf2_static_hz"


def flight(sha, d=26, hz=120):
    raw = {
        "rollPID": f"30,40,{d}",
        CUT: str(hz),
        "dterm_lpf2_type": "0",
        "pid_process_denom": "2",
        "looptime": "125",
    }
    log = {
        "sha256": sha,
        "family": "2025.12.x",
        "firmware": "Betaflight 2025.12.0-beta (9d3558c3f) FC",
        "board": "FC",
        "nominal_hz": 2000,
        "parameters": resolve(raw, "2025.12.x"),
        "capabilities": {"clock_valid": True},
        "free_flight_ranges": [[0, 1000]],
        "fields": {},
    }
    return Flight((sha, 0), log, "uid", Hardware("AOS"), None, 0)


def test_file_independence_and_isolated_changes():
    a, b = flight("a"), flight("b", 27)
    duplicate = replace(b, key=("b", 10))
    assert (
        multivol.audit([a, b, duplicate], a.key, "rollPID.D")[b.key].status
        == "duplicate"
    )
    assert multivol.recorded_step(a, flight("c"), "rollPID.D").status == "repeat"
    assert multivol.recorded_step(a, b, "rollPID.D").status == "isolated"
    assert (
        multivol.recorded_step(a, flight("c", 27, 121), "rollPID.D").status
        == "multiple"
    )
    assert multivol.recorded_step(a, flight("d", hz=121), CUT).status == "isolated"
    assert multivol.recorded_step(a, flight("e", hz=180), CUT).status == "outside"
    assert (
        multivol.recorded_step(a, replace(b, uid="x"), "rollPID.D").status == "hardware"
    )


def test_rebuild_trial_native_units_and_guards(monkeypatch):
    a, b = flight("a"), flight("b", 27)
    monkeypatch.setattr(multivol, "live_flights", lambda *_: (a, b))
    x = Sample(GRID, 5, 50, 6, 3, 1, 25, 10)
    y = replace(x, rebound=4, inverse_dps=20, noise=2)
    monkeypatch.setattr(multivol, "compare", lambda *a, **kw: aggregate([(x, y)]))

    def rebuild():
        return multivol.reviewed_trial(
            None, [a.log, b.log], "roll", "rollPID.D", validation=True, minimum_pairs=1
        )

    config, trial = rebuild()
    assert config == gains.configuration(a.log)
    assert trial.deltas == {
        "error_rms": 0,
        "d_power": -5,
        "rebound": -5,
        "margin_percent": 0,
    }
    y = replace(y, margin=0)
    with pytest.raises(ValueError, match="saturation"):
        rebuild()
    b = replace(b, key=("a", 120))
    with pytest.raises(ValueError, match="indépendants"):
        rebuild()


def test_filter_requires_three_axes_and_reviewed_steps(monkeypatch):
    session = flight("active").log
    cfg = gains.configuration(session)
    readings = {
        k: {"value": 3, "count": 3, "eligible": 3, "reference": "frames"}
        for k in gains.GUARDS
    }
    context = {axis: {"gains": {"readings": readings}} for axis in AXES}
    checks = {
        f"{k}/{axis}": {"status": "clear"}
        for axis in AXES
        for k in ("notches.rpm", "motors.low", "filters.attenuation", "filters.gyro")
    }
    trials = tuple(
        gains.Trial(
            f"a{i}",
            f"b{i}",
            (CUT,),
            119,
            {k: -1 if k == "d_power" else 0 for k in gains.GUARDS},
            bool(i),
        )
        for i in range(2)
    )
    rule = gains.Calibration(
        "fixture",
        cfg,
        CUT,
        {k: (1, 4) for k in gains.GUARDS},
        0.5,
        {k: 0 for k in gains.GUARDS if k != "d_power"},
        1,
        500,
        trials,
    )
    registry = {(cfg, CUT, axis): rule for axis in AXES}
    monkeypatch.setattr(filters, "QUALIFIED", registry)

    def run():
        plan = {"checks": checks, "filters": filters.analyze(session, context)}
        row = plan["filters"]["stages"][3]
        for axis in AXES:
            row["replay"][axis]["field"] = "fixture"
        filters.qualify(session, context, plan)
        plan["synthesis"] = synthesis.resolve([row])
        return plan, row["proposal"]

    plan, p = run()
    assert p["axes"] == list(AXES) and p["unit"] == "Hz" and p["first_trial"] == 119
    assert {t["axis"] for t in p["evidence"]} == set(AXES)
    registry[cfg, CUT, "pitch"] = replace(
        rule, trials=tuple(replace(t, validation=not t.validation) for t in trials)
    )
    assert run()[1] is None
    registry[cfg, CUT, "pitch"] = rule
    pytest.importorskip("PySide6")
    from pid_tune.desktop.setting_rows import filters as rows

    shown = next(r for r in rows(session, plan, "pitch") if r.key == "dterm_lpf2")
    assert shown.target == "119 Hz" and "-1 Hz" in shown.why
    checks["motors.low/yaw"]["status"] = "blocked"
    assert run()[1] is None
    checks["motors.low/yaw"]["status"] = "clear"
    registry.pop((cfg, CUT, "pitch"))
    assert run()[1] is None
