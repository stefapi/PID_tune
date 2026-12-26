from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from pid_tune.analysis.bode import bode
from pid_tune.analysis.chirp import analyze, candidates, combine


def test_delay_plateau_and_first_crossing():
    f = np.arange(41, dtype=float)
    h = 10 ** ((2 - np.maximum(f - 10, 0) * 2) / 20) * np.exp(-2j * np.pi * f * 0.025)
    reasons = np.full(len(f), "", dtype="U8")
    curve = bode(f, h, np.ones(len(f)), reasons)
    assert curve.plateau_db == pytest.approx(2)
    assert curve.cutoff_hz == pytest.approx(11.5)
    assert curve.phase_deg[-1] == pytest.approx(-360)
    np.testing.assert_allclose(curve.delay_ms[3:-2], 25)
    reasons[10] = "gap"
    curve = bode(f, h, np.ones(len(f)), reasons)
    assert curve.cutoff_hz is None and curve.status == "gap"
    assert np.isnan(curve.delay_ms[8:13]).all()
    assert curve.bands == ((1, 10), (11, 41))
    h[2] *= 2
    assert bode(f, h, np.ones(len(f)), reasons).status == "plateau"


@pytest.fixture
def signal():
    n = 20000
    t = np.arange(n + 4000) * 500
    phase = 2 * np.pi * 10 * np.expm1(np.arange(n) * np.log(200) / n) / np.log(200)
    x = np.pad(80 * np.sin(phase), (0, 4000))
    p = np.pad(np.round((phase % (2 * np.pi)) * 5000), (0, 4000))
    values = {"setpoint[0]": x, "gyroADC[0]": x.copy(), "debug[0]": p}
    item = {"start": 0, "end": len(t), "axis": "roll"}
    session = {
        "firmware": "Betaflight 2025.12.0-beta (9d3558c3f) FC",
        "family": "2025.12.x",
        "chirp_debug_configured": True,
        "measured_hz": 2000,
        "nominal_hz": 2000,
        "parameters": {
            "chirp_frequency_start_deci_hz": {"value": 10},
            "chirp_frequency_end_deci_hz": {"value": 2000},
            "chirp_time_seconds": {"value": 10},
        },
        "capabilities": {"clock_valid": True},
        "interruptions": [],
        "flight_segments": [
            dict(
                **item,
                mode="acro",
                armed=True,
                chirp_requested=True,
                rx_or_failsafe_issue=False,
            )
        ],
    }
    data = SimpleNamespace(
        session=session,
        time=t,
        values=values,
        channels={k: SimpleNamespace(unit="deg/s") for k in values},
        by_time=True,
    )
    return data, item


def test_sweep_active_support_and_repetition(signal):
    data, item = signal
    q = analyze(data, item)
    assert not q.reason and q.first == 1 and q.stop == 20000
    c = q.curve
    assert c.status == "not_seen" and c.bands
    assert np.isnan(c.transfer[c.frequency > 200]).all()
    np.testing.assert_allclose(c.transfer[np.isfinite(c.transfer)], 1)
    assert combine([q]) is None and combine([q, q]) is None
    other = replace(q, first=q.stop, stop=2 * q.stop)
    assert combine([q, replace(other, axis="yaw")]) is None
    assert (
        combine([q, replace(other, curve=replace(c, frequency=c.frequency + 1))])
        is None
    )
    h = c.transfer.copy() * 1.1
    h[5] *= 1j
    h[8] = np.nan
    ref = combine([q, replace(other, curve=replace(c, transfer=h))])
    assert ref.curve.transfer[4] == pytest.approx(1.05)
    assert ref.curve.reasons[5] == "dispersion"
    assert ref.curve.reasons[8] == "intersection"
    assert np.isnan(ref.curve.delay_ms[3:11]).all()
    with pytest.raises(InterruptedError):
        analyze(data, item, lambda: True)


def test_refusals_and_pending_inspection(signal):
    data, item = signal
    s = data.session
    (pending,) = candidates(s)
    assert analyze(data, pending).reason == "axis"
    assert analyze(data, dict(item, end=18000)).reason == "duration"
    data.values["gyroADC[0]"][40] = np.nan
    assert analyze(data, item).reason == "missing"
    data.values["gyroADC[0]"][40] = 0
    data.values["setpoint[0]"][:] = 1
    assert analyze(data, item).reason == "axis"
    data.values["debug[0]"][800:1000] = 0
    assert analyze(data, item).reason == "phase"
    s["interruptions"] = [{"frame": 30}]
    assert analyze(data, item).reason == "break"
    s["chirp_debug_configured"] = False
    assert analyze(data, item).reason == "debug"
    s["firmware"] = "Betaflight 2025.12.0-beta (unknown)"
    assert analyze(data, item).reason == "firmware"
