from pathlib import Path

import numpy as np
import pytest

from pid_tune.analysis.chain import LEGACY, MODERN, chain
from pid_tune.blackbox.headers import parameters, sessions
from pid_tune.blackbox.settings import resolve


def modern(**settings):
    headers = {"looptime": "125", "pid_process_denom": "2", **settings}
    return chain(
        {
            "firmware": "Betaflight 2025.12.0-beta (9d3558c3f) FC",
            "family": "2025.12.x",
            "parameters": resolve(headers, "2025.12.x"),
        }
    )


@pytest.mark.parametrize(("code", "order"), [(0, 1), (2, 2), (3, 3)])
def test_nominal_pt_impulse(code, order):
    result = modern(
        gyro_lpf2_static_hz="300",
        gyro_lpf2_type=str(code),
        dterm_lpf2_type=str(code),
        dterm_lpf2_static_hz="100",
    )
    gyro, d = result.stages[0], result.stages[-1]
    assert gyro.rate == 8000 and d.rate == 4000
    for stage in (gyro, d):
        impulse = np.zeros(1024)
        impulse[0] = 1
        tau = np.sqrt(2 ** (1 / order) - 1) / (2 * np.pi * stage.cutoff)
        gain = 1 / (1 + tau * stage.rate)
        for _ in range(order):
            state = 0.0
            for i, v in enumerate(impulse):
                state += gain * (v - state)
                impulse[i] = state
        hz = np.fft.rfftfreq(len(impulse), 1 / stage.rate)
        np.testing.assert_allclose(stage.transfer(hz), np.fft.rfft(impulse), atol=1e-8)
        with pytest.raises(ValueError):
            stage.transfer(np.array([stage.rate]))


def test_dynamic_and_incomplete():
    stages = modern(
        gyro_lpf1_dyn_hz="80,200",
        gyro_lpf1_static_hz="0",
        gyro_lpf1_type="0",
        gyro_lpf2_static_hz="0",
        rpm_filter_harmonics="3",
        dshot_bidir="0",
        gyro_notch_hz="0,300",
        gyro_notch_cutoff="200,400",
        dterm_lpf2_type="99",
        dterm_lpf2_static_hz="120",
    ).stages
    assert [s.enabled for s in stages] == [
        False,
        False,
        False,
        None,
        True,
        None,
        None,
        None,
        None,
    ]
    assert "80–200" in stages[4].setting
    for s in stages:
        with pytest.raises(ValueError):
            s.transfer(np.array([0]))
    assert (
        not modern(looptime="0", gyro_lpf2_static_hz="100", gyro_lpf2_type="0")
        .stages[0]
        .modeled
    )


@pytest.mark.parametrize(
    "firmware",
    [None, "Betaflight 2025.12.0-beta (other)", "Betaflight 3.1.5 (4646f9d)"],
)
def test_order_requires_revision_and_family(firmware):
    p = resolve({"gyro_lowpass_hz": "90", "dterm_lpf2_type": "1"}, "unknown")
    result = chain({"firmware": firmware, "family": "2025.12.x", "parameters": p})
    assert not result.stages and not result.layout
    assert result.raw == ("dterm_lpf2_type = 1", "gyro_lowpass_hz = 90")


def test_reviewed_headers():
    root = Path(__file__).resolve().parents[1]
    files = [
        *sorted((root / "data/blackbox/chirp").glob("*.bbl")),
        root / "data/blackbox/stock_tune.bfl",
        root / "data/blackbox/good_tune.bbl",
    ]
    assert len(files) == 9
    for f in files:
        s = max(sessions(f), key=lambda x: x.end - x.offset)
        result = chain(
            {
                "firmware": s.headers["Firmware revision"],
                "family": s.family,
                "parameters": parameters(s),
            }
        )
        assert all(stage.enabled is not None for stage in result.stages)
        if f.parent.name == "chirp":
            assert result.layout is MODERN
            assert [stage.key for stage in result.stages] == [
                "gyro_lpf2",
                "rpm",
                "gyro_notch1",
                "gyro_notch2",
                "gyro_lpf1",
                "dyn_notch",
                "dterm_notch",
                "dterm_lpf1",
                "dterm_lpf2",
            ]
            assert result.stages[1].enabled and result.stages[5].enabled
            assert result.stages[0].modeled
            if f.name == "8.bbl":
                assert not result.stages[4].enabled
                assert not result.stages[7].modeled and result.stages[7].enabled
        else:
            assert result.layout is LEGACY
            assert [stage.key for stage in result.stages] == [
                "gyro_lpf1",
                "gyro_notch1",
                "gyro_notch2",
                "dterm_notch",
                "dterm_lpf1",
            ]
