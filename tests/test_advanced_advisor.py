"""Throttle models, regime boundaries, telemetry and scoped abstention."""

from types import SimpleNamespace

import numpy as np
import pytest

from pid_tune.advisor import advanced, gains
from pid_tune.blackbox.settings import resolve


def sample(**edits):
    headers = {
        "tpa_mode": "0",
        "tpa_rate": "50",
        "tpa_breakpoint": "1400",
        "tpa_low_rate": "20",
        "tpa_low_breakpoint": "1050",
        "tpa_low_always": "0",
        "dshot_bidir": "1",
        "motor_poles": "12",
        "dyn_idle_min_rpm": "25",
        "anti_gravity_gain": "100",
        "anti_gravity_cutoff_hz": "5",
        "iterm_relax": "1",
        "iterm_relax_type": "1",
        "iterm_relax_cutoff": "15",
        **edits,
    }
    session = {
        "firmware": "Betaflight 2025.12.0-beta (9d3558c3f) FC",
        "family": "2025.12.x",
        "parameters": resolve(headers, "2025.12.x"),
        "capabilities": {"mixer_throttle": True},
        "free_flight_ranges": [[0, 120], [120, 240]],
        "fields": {
            "setpoint[3]": {"unit": "%"},
            "axisD[0]": {"unit": "raw"},
            "axisI[0]": {"unit": "raw"},
            "motor[0]": {},
            "motor[1]": {},
            "eRPM[0]": {"unit": "raw_eRPM"},
            "eRPM[1]": {"unit": "raw_eRPM"},
        },
    }
    return SimpleNamespace(
        session=session,
        time=np.arange(240) * 1000,
        values={
            "setpoint[3]": np.repeat([1.0, 50.0], 120),
            "axisD[0]": np.repeat([-3, 4], 120),
            "axisI[0]": np.arange(240),
            "motorHz[0]": np.full(240, 60.0),
            "motorHz[1]": np.full(240, 40.0),
        },
    )


def test_tpa_inverse_discrete_and_inactive():
    assert advanced.tpa_model(50, 1400, 70) == 0.75
    assert advanced.tpa_interval(1400, 70, 30, 1) == (58, 62)
    assert advanced.tpa_interval(1400, 70, 30, 0) == (60, 60)
    assert advanced.tpa_interval(1400, 70, 30.1, 0) is None
    assert advanced.tpa_interval(1400, 40, 0, 1) is None
    assert advanced.tpa_model(20, 1050, 2.5, low=True) == 0.9
    assert advanced.tpa_interval(1050, 2.5, 10, 0, low=True) == (20, 20)
    assert advanced.tpa_interval(1050, 6, 0, 1, low=True) is None
    assert advanced.tpa_model(80, 2000, 100) == pytest.approx(0.2)
    for gas in (-1, 101, float("nan")):
        with pytest.raises(ValueError):
            advanced.tpa_model(50, 1400, gas)


def rows(monkeypatch, data):
    monkeypatch.setattr(advanced, "link", lambda d, axis, a, b, *rest: (a, b))
    results = SimpleNamespace(
        axes=[
            SimpleNamespace(axis=a, evidence=(), contributions=None)
            for a in ("roll", "pitch", "yaw")
        ]
    )
    event = SimpleNamespace(
        kind="throttle", direction=1, first=5, stop=30, partial=False
    )
    report = advanced.analyze(data, results, [event], lambda: False)
    assert all(r["proposal"] is None for r in report)
    return {(r["family"], r["axis"]): r for r in report}


def test_complete_regimes_and_idle(monkeypatch):
    data = sample()
    report = rows(monkeypatch, data)
    assert len(report) == 15
    a, b = report["tpa", "roll"]["measures"]
    assert (a["value"], b["value"]) == (3, 4)
    assert report["low_tpa", "roll"]["reason"] == "low_latch"
    assert report["relax", "yaw"]["reason"] == "axis_excluded"
    assert ("gravity", "yaw") not in report
    assert report["gravity", "roll"]["measures"][0]["value"] == 24
    idle = report["idle", None]
    assert idle["target_rpm"] == 2500
    assert [m["value"] for m in idle["measures"]] == [2400, 100]
    data.values["motorHz[1]"][40:81] = 0
    assert rows(monkeypatch, data)["idle", None]["reason"] == "missing_idle"
    data.session["free_flight_ranges"] = [[0, 60], [60, 120], [120, 240]]
    assert rows(monkeypatch, data)["tpa", "roll"]["reason"] == "missing_regime"


def test_reject_unknown_parameters_and_units(monkeypatch):
    data = sample(
        tpa_mode="9",
        tpa_low_breakpoint="1500",
        dyn_idle_min_rpm="0",
        anti_gravity_gain="0",
    )
    result = rows(monkeypatch, data)
    assert result["tpa", "roll"]["reason"] == "invalid_setting"
    assert result["low_tpa", "roll"]["reason"] == "invalid_setting"
    assert result["idle", None]["reason"] == "disabled"
    assert result["gravity", "roll"]["reason"] == "disabled"
    data = sample()
    data.session["fields"]["eRPM[0]"]["unit"] = "rpm"
    assert rows(monkeypatch, data)["idle", None]["reason"] == "missing_idle"
    data.session["fields"]["setpoint[3]"]["unit"] = "raw"
    assert rows(monkeypatch, data)["tpa", "roll"]["reason"] == "missing_gas"


def test_dynamic_radio_estimates_are_not_user_changes():
    a = sample(
        rc_smoothing_active_cutoffs_ff_sp_thr="41,41", rc_smoothing_rx_smoothed="150"
    )
    b = sample(
        rc_smoothing_active_cutoffs_ff_sp_thr="40,41", rc_smoothing_rx_smoothed="149"
    )
    assert gains.configuration(a.session) == gains.configuration(b.session)
    assert gains.configuration(a.session) != gains.configuration(
        sample(rc_smoothing_setpoint_cutoff="41").session
    )
