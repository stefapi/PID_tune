"""T13 · speed references, coverage and recurring peaks."""

from dataclasses import replace

import numpy as np
import pytest

from pid_tune.analysis.noise import spectra
from pid_tune.analysis.regimes import (
    Conditions,
    conditions,
    persistent_peaks,
    regime_map,
)


def session(poles=12):
    return {
        "family": "2025.12.x",
        "fields": {"eRPM[5]": {"unit": "raw_eRPM"}, "eRPM[1]": {"unit": "raw_eRPM"}},
        "capabilities": {"mixer_throttle": True},
        "parameters": {"motor_poles": {"value": poles}},
    }


def fixture():
    x = np.arange(1000)
    n = spectra(
        x * 1000, np.zeros(1000), 1000, [(i, i + 250) for i in range(0, 1000, 250)]
    )
    values = {
        "setpoint[3]": np.repeat([0.0, 1.0, 100.0, 101.0], 250),
        "eRPM[5]": np.repeat([360.0, 720.0, 0.0, np.nan], 250),
        "eRPM[1]": np.full(1000, 360.0),
    }
    return n, values


def test_bins_linear_power_and_coverage():
    n, v = fixture()
    n.psd[0, 10] = 2
    n.psd[1, 10] = 10
    c = conditions(n, session(), v)
    gas = regime_map(n, c, "gas", "eRPM[5]")
    assert gas.members[0].tolist() == [0, 1] and gas.members[-1].tolist() == [2]
    assert gas.psd[0, 10] == 6 and gas.psd[0, 0] == 0
    assert np.isnan(gas.psd[1]).all()
    assert gas.rotation[0] == 150 and np.isnan(gas.rotation[-1])
    rpm = regime_map(n, c, "rpm", "eRPM[5]")
    assert sum(map(len, rpm.members)) == 2
    np.testing.assert_array_equal(rpm.rotation[rpm.coverage > 0], [100, 200])
    assert np.nanmax(rpm.harmonic(3, 500)) == 300
    assert np.isfinite(rpm.harmonic(3, 500)).sum() == 1
    assert sum(map(len, regime_map(n, c, "rpm", "eRPM[1]").members)) == 4
    assert not persistent_peaks(rpm, n.frequency)


def test_pole_entry_does_not_change_raw_or_recompute_spectra():
    n, v = fixture()
    c = conditions(n, session(None), v)
    electric = regime_map(n, c, "electrical", "eRPM[1]")
    assert electric.edges[-1] == 40000 and np.isnan(electric.rotation).all()
    with pytest.raises(ValueError, match="unknown"):
        regime_map(n, c, "rpm", "eRPM[1]")
    for bad in [0, 1, 13, 256]:
        with pytest.raises(ValueError):
            regime_map(n, c, "rpm", "eRPM[1]", bad)
    for poles, hz in [(12, 100), (24, 50)]:
        m = regime_map(n, c, "rpm", "eRPM[1]", poles)
        assert np.nanmax(m.rotation) == hz
    assert c.poles is None and np.all(c.electrical["eRPM[1]"] == 36000)
    assert np.all(v["eRPM[1]"] == 360)
    assert np.isnan(regime_map(n, c, "gas", "eRPM[1]").rotation).all()


def test_unreliable_telemetry_never_uses_throttle_as_rpm():
    n, v = fixture()
    v["eRPM[1]"][::250] = 65535
    for s in (
        session(),
        dict(session(), family="unknown"),
        dict(session(), parameters={"dshot_bidir": {"value": 0}}),
    ):
        c = conditions(n, s, v)
        with pytest.raises(ValueError):
            regime_map(n, c, "rpm", "eRPM[1]", 12)
        assert np.isnan(regime_map(n, c, "gas", "eRPM[1]").rotation).all()
    with pytest.raises(InterruptedError):
        conditions(n, session(), v, lambda: True)


def test_sweep_harmonic_and_fixed_peak():
    t = np.arange(40000) / 2000
    phase = 2 * np.pi * (110 * t + 5 * t * t)
    x = 3 * np.sin(phase) + 2 * np.sin(2 * phase) + np.cos(2 * np.pi * 720 * t)
    n = spectra(t * 1e6, x, 2000, [(0, len(t))])
    c = Conditions(None, {"eRPM[1]": (110 + 10 * n.centers_us / 1e6) * 360}, 12)
    m = regime_map(n, c, "rpm", "eRPM[1]")
    peaks = persistent_peaks(m, n.frequency)
    assert {p.rank for p in peaks} == {0, 1, 2}
    for p in peaks:
        expected = m.rotation[p.groups] * p.rank if p.rank else 720
        np.testing.assert_allclose(n.frequency[p.bins], expected, atol=16)
        assert p.prominence_db >= 6 and p.width_hz >= n.resolution and p.density > 0
    assert not persistent_peaks(replace(m, psd=m.psd * 0), n.frequency)


def test_peak_amplitude_is_quadratic_mean_in_signal_units():
    t = np.arange(2000) / 2000
    x = 7 * np.sin(2 * np.pi * 180 * t)
    n = spectra(t * 1e6, x, 2000, [(0, len(t))])
    grid = regime_map(n, Conditions(np.arange(len(n.starts)) * 10, {}, None), "gas")
    (peak,) = persistent_peaks(grid, n.frequency)
    assert peak.rank == 0 and peak.amplitude == pytest.approx(7, abs=0.001)
