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


def tpa_report(monkeypatch, fault="", **settings):
    import json

    from pid_tune.advisor import hypotheses, tpa

    data = sample(**settings)
    n = 128
    gas = np.repeat([30.0, 70.0] * 4, n)
    t = np.arange(len(gas))
    high = gas > 40
    amplitude = np.where(high, 8.0, 1.0)
    if fault == "mixed":
        amplitude[4 * n :] = 1.0
    if fault == "steady":
        amplitude[:] = 8.0
    data.time = t * 1000
    data.session.update(measured_hz=1000, free_flight_ranges=[[0, len(t)]])
    data.session["capabilities"]["clock_valid"] = True
    data.values = {
        "setpoint[3]": gas,
        "motorMargin": np.full(len(t), 25.0),
        "axisD[0]": amplitude * np.sin(2 * np.pi * 125 * t / 1000),
        "gyroADC[0]": amplitude
        * np.sin(2 * np.pi * (195 if fault == "different" else 125) * t / 1000),
    }
    for k in (*tpa.COMMANDS, "gyroADC[0]"):
        data.session["fields"][k] = {"unit": "deg/s"}
        data.values.setdefault(k, np.zeros(len(t)))
    if fault == "saturation":
        data.values["motorMargin"][high] = 0
    if fault == "turn":
        data.values["setpoint[1]"][high] = 35
    if fault == "gap":
        data.time[n + 32 :] += 10000
        data.time[3 * n + 32 :] += 10000
    if fault == "nan":
        data.values["gyroADC[0]"][n + 1] = np.nan
    if fault == "low_rate":
        data.session["measured_hz"] = 500
    if fault == "single":
        data.values["setpoint[3]"][n:] = 70.0
    monkeypatch.setattr(tpa, "link", lambda d, axis, a, b, *rest: [int(a), int(b)])
    report = list(rows(monkeypatch, data).values())
    plan = {
        "gains": {"rows": []},
        "filters": {"stages": []},
        "advanced": {"rows": report, "reason": None},
        "checks": {},
        "synthesis": {"conflicts": [], "proposals": []},
    }
    hypotheses.suggest(data.session, {}, plan)
    return data.session, json.loads(json.dumps(plan, allow_nan=False))


@pytest.mark.parametrize("rate,mode,upper", [(50, 0, 52), (65, 1, 66), (80, 1, 81)])
def test_shared_tpa_trial(monkeypatch, rate, mode, upper):
    from pid_tune.advisor import hypotheses

    s, plan = tpa_report(monkeypatch, tpa_rate=str(rate), tpa_mode=str(mode))
    trial = plan["advanced"]["hypothesis"]
    assert (
        trial["axes"] == ["roll", "pitch", "yaw"] and trial["parameter"] == "tpa_rate"
    )
    assert (trial["lower"], trial["upper"], trial["value"]) == (
        rate + 1,
        upper,
        rate + 1,
    )
    e = trial["evidence"]
    assert e["support"] == e["valid"] == 4 and e["frequency_hz"] == 125
    assert e["below"] == [0, 128] and e["above"] == [128, 256]
    assert e["trial_factor"] == pytest.approx(1 - (rate + 1) / 200)
    assert e["d_rms"] == pytest.approx([1 / np.sqrt(2), 8 / np.sqrt(2)], rel=0.001)
    assert not plan["synthesis"]["proposals"]
    plan["synthesis"]["conflicts"] = ["tpa_rate"]
    hypotheses.suggest(s, {}, plan)
    assert "hypothesis" not in plan["advanced"]


@pytest.mark.parametrize(
    "fault",
    [
        "steady",
        "different",
        "turn",
        "mixed",
        "saturation",
        "gap",
        "nan",
        "low_rate",
        "single",
    ],
)
def test_tpa_no_trial_on_ambiguous_evidence(monkeypatch, fault):
    _, plan = tpa_report(monkeypatch, fault)
    assert "hypothesis" not in plan["advanced"]


def test_tpa_guided_shared_and_stale(monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    from pid_tune.desktop.setting_rows import advanced as display

    s, plan = tpa_report(monkeypatch)
    for axis in ("roll", "pitch", "yaw"):
        row, low, *_ = display(s, plan, axis)
        assert row.target == "51 %" and row.exploratory and "51–52" in row.why
        assert "4/4" in row.why and "1400" in row.why
        assert low.target == "—"
    s["parameters"] = sample(tpa_breakpoint="1450").session["parameters"]
    assert next(display(s, plan, "roll")).target == "—"


def test_tpa_panel_proofs_and_reset(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from pid_tune.desktop.advanced import AdvancedPanel

    app = widgets.QApplication.instance() or widgets.QApplication([])
    s, plan = tpa_report(monkeypatch)
    opened = []
    panel = AdvancedPanel(SimpleNamespace(session=s, jump=opened.append))
    panel.present({"plan": plan}, "roll")
    assert "51 %" in panel.grid.item(0, 4).text()
    assert "4/4" in panel.note.text()
    assert panel.proofs.count() == 4
    panel.open.click()
    assert opened == [[128, 256]]
    panel.proofs.setCurrentIndex(2)
    panel.open.click()
    assert opened[-1] == [0, 128]
    _, alternate = tpa_report(monkeypatch, "mixed")
    panel.present({"plan": alternate}, "roll")
    assert "2/4" in panel.note.text() and "51 %" not in panel.grid.item(0, 4).text()
    assert panel.proofs.count() == 4
    panel.close()
    app.processEvents()
