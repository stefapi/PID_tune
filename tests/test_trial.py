"""T24: distinguish the nominal model, admissible sampled input and refusal."""

from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

from pid_tune.analysis.trial import attenuation, inlet, replay, theoretical, trial
from pid_tune.blackbox.settings import resolve


def sample(**changes):
    headers = {
        "looptime": "125",
        "pid_process_denom": "2",
        "dterm_notch_hz": "0",
        "dterm_lpf1_dyn_hz": "0,0",
        "dterm_lpf1_type": "0",
        "dterm_lpf1_static_hz": "0",
        "dterm_lpf2_type": "0",
        "dterm_lpf2_static_hz": "120",
        "gyro_lpf2_static_hz": "600",
        "gyro_lpf2_type": "0",
        **changes,
    }
    t = np.arange(16000) * 250
    session = {
        "parameters": resolve(headers, "2025.12.x"),
        "family": "2025.12.x",
        "firmware": "Betaflight 2025.12.0-beta (9d3558c3f) FC",
        "nominal_hz": 4000,
        "measured_hz": 4000,
        "capabilities": {"clock_valid": True},
        "fields": {"gyroADC[0]": {"unit": "deg/s"}},
        "frames": len(t),
    }
    return SimpleNamespace(
        time=t,
        values={"gyroADC[0]": np.sin(2 * np.pi * 200 * t / 1e6)},
        by_time=True,
        session=session,
    )


@pytest.mark.parametrize("order", [1, 2, 3])
def test_response_and_replay(order):
    data = sample()
    snapshot = deepcopy(data.session)
    test = trial(data.session, "dterm_lpf2", f"PT{order}", 160, 150, 250)
    result = replay(data, 0, 0, len(data.time), test)
    assert result.windows > 20 and result.warmup > 1
    assert data.session == snapshot
    for i, stage in enumerate((test.reference, test.variant)):
        n = int(stage.kind[-1])
        k = 2 * np.pi * stage.cutoff / 4000 / np.sqrt(2 ** (1 / n) - 1)
        ratio = (k**2 / (k**2 + 2 * (1 + k) * (1 - np.cos(np.pi / 10)))) ** n
        assert result.power[i] == pytest.approx(0.5 * ratio, rel=1e-6)
        assert result.derivative[i] == pytest.approx(
            0.5 * ratio * (8000 * np.sin(np.pi / 20)) ** 2, rel=1e-6
        )
        f = np.linspace(150, 250, 10001)
        db, phase, delay = theoretical(stage, f)
        assert db[5000] == pytest.approx(-10 * np.log10(ratio))
        assert delay[5000] == pytest.approx(
            -1000 * np.gradient(phase, f)[5000] / 360, rel=1e-7
        )
        assert attenuation(stage, 150, 250) == pytest.approx(
            -10 * np.log10(np.trapezoid(10 ** (-db / 10), f) / 100)
        )


def test_identity_gaps_and_clock():
    d = sample()
    test = trial(d.session, "dterm_lpf2", "PT1", 120, 0, 2000)
    assert test.reference == test.variant
    r = replay(d, 0, 0, len(d.time), test)
    assert r.power[0] == r.power[1]
    d.values["gyroADC[0]"][6000] = np.nan
    d.session["interruptions"] = [{"frame": 9000}]
    assert replay(d, 0, 0, len(d.time), test).windows < r.windows
    with pytest.raises(InterruptedError):
        replay(d, 0, 0, len(d.time), test, lambda: True)
    with pytest.raises(ValueError, match="aligned"):
        replay(d, 0, 8500, 9500, test)
    d.time *= 2
    with pytest.raises(ValueError, match="aligned"):
        replay(d, 0, 0, len(d.time), test)


def test_refuse_decimation_and_wrong_stage_input():
    d = sample()
    gyro = trial(d.session, "gyro_lpf2", "PT3", 120, 0, 500)
    with pytest.raises(ValueError, match="Sample rate"):
        inlet(d.session, gyro.reference, 0)
    d = sample(pid_process_denom="1")
    d.session.update(measured_hz=8000, nominal_hz=8000)
    with pytest.raises(ValueError, match="Missing input"):
        inlet(d.session, gyro.reference, 0)
    d.session["fields"]["gyroUnfilt[0]"] = {"unit": "deg/s"}
    assert inlet(d.session, gyro.reference, 0) == "gyroUnfilt[0]"
    d = sample(dterm_lpf1_dyn_hz="90,180")
    with pytest.raises(ValueError, match="Intermediate"):
        inlet(
            d.session, trial(d.session, "dterm_lpf2", "PT2", 150, 0, 500).reference, 0
        )
    with pytest.raises(ValueError, match="modelled"):
        trial(d.session, "dterm_lpf1", "PT1", 90, 0, 500)


@pytest.mark.parametrize(
    ("kind", "cutoff", "low", "high"),
    [
        ("PT1", 2000, 0, 500),
        ("PT2", 0, 0, 500),
        ("FIR", 100, 0, 500),
        ("PT3", 100, 90, 90),
        ("PT1", 100, 0, 2001),
    ],
)
def test_bad_parameters(kind, cutoff, low, high):
    with pytest.raises(ValueError):
        trial(sample().session, "dterm_lpf2", kind, cutoff, low, high)
