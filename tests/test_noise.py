"""Calibrated one-sided FFT and window provenance (0.4-A)."""

import numpy as np
import pytest

from pid_tune.analysis.noise import spectra


@pytest.mark.parametrize("rate", [1000, 2000, 4000, 8000])
def test_amplitude_power_and_nyquist(rate):
    t = np.arange(rate * 2) / rate
    x = 90 + 6 * np.sin(2 * np.pi * 40 * t) + 2 * np.cos(2 * np.pi * 200 * t)
    n = spectra(t * 1e6, x, rate, [(0, len(t))])
    assert n.resolution == 4 and len(n.starts) == 15
    assert n.frequency[-1] == rate / 2
    assert n.amplitude[10] == pytest.approx(6, abs=0.001)
    assert n.amplitude[50] == pytest.approx(2, abs=0.001)
    np.testing.assert_allclose(n.band(20, 90), 18, atol=0.001)
    np.testing.assert_allclose(n.band(0, rate / 2), 20, atol=0.001)
    edge = spectra(t * 1e6, (-1.0) ** np.arange(len(t)) * 3, rate, [(0, len(t))])
    assert edge.amplitude[-1] == pytest.approx(3)
    np.testing.assert_allclose(edge.band(0, rate / 2), 9)
    with pytest.raises(ValueError):
        n.band(0, rate / 2 + 0.1)
    with pytest.raises(ValueError):
        n.band(1, 2)


def test_native_grid_and_gaps():
    time = np.arange(1500) * 1000
    x = np.zeros(len(time))
    time[9] += 600
    x[490] = np.nan
    ranges = [(0, 750), (750, 1500)]
    n = spectra(time, x, 1000, ranges)
    assert (n.rejected_clock, n.rejected_missing) == (1, 2)
    assert n.starts.tolist() == [125, 500, 750, 875, 1000, 1125, 1250]
    assert n.segments.tolist() == [0, 0, 1, 1, 1, 1, 1]
    local = n.local(len(time), 20, 90)
    assert np.isnan(local[0]) and np.isnan(local[490])
    assert (local[n.starts + 125] == 0).all()
    zoom = spectra(time, x, 1000, ranges, first=855, stop=1260)
    assert zoom.starts.tolist() == [875, 1000]
    assert not spectra(time, x, 1000, ranges, first=100, stop=200).starts.size
    with pytest.raises(InterruptedError):
        spectra(time, x, 1000, ranges, cancelled=lambda: True)


def test_parseval_and_fixed_tone_with_sweep():
    rate = 2000
    t = np.arange(rate * 10) / rate
    x = 2 * np.sin(2 * np.pi * 180 * t) + 6 * np.sin(2 * np.pi * (260 * t + 15 * t * t))
    n = spectra(t * 1e6, x, rate, [(0, len(x))])
    peak = n.frequency[n.psd.argmax(axis=1)]
    np.testing.assert_allclose(peak, 260 + 30 * n.centers_us / 1e6, atol=2.1)
    np.testing.assert_allclose(n.band(150, 210), 2, atol=0.001)
    taper = np.hanning(n.size)
    for start, power in zip(n.starts, n.psd, strict=True):
        block = x[start : start + n.size]
        expected = np.sum(((block - block.mean()) * taper) ** 2) / np.sum(taper**2)
        assert power.sum() * n.resolution == pytest.approx(expected, rel=1e-12)
