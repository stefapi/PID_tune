"""T14 · simultaneous gyro pairs, H1 and local phase regression."""

import numpy as np
import pytest

from pid_tune.analysis.filtering import compare, group_delay, gyro_channels, markers
from pid_tune.analysis.noise import spectra
from pid_tune.blackbox.settings import resolve


def grid(x, rate=2000):
    return spectra(np.arange(len(x)) * 1e6 / rate, x, rate, [(0, len(x))])


@pytest.mark.parametrize("rate", [1000, 2000, 4000])
def test_known_filter_and_delay(rate):
    # Three-tap symmetric FIR plus two additional samples, i.e. delay 3/Fs.
    x = np.random.default_rng(42).standard_normal(rate * 30)
    y = np.convolve(x, [0, 0, 0.25, 0.5, 0.25])[: len(x)]
    n = grid(x, rate)
    r = compare(n, x, y)
    f = r.frequency
    valid = (f >= 20) & (f <= rate * 0.35)
    expected = np.cos(np.pi * f[valid] / rate) ** 2
    np.testing.assert_allclose(
        r.attenuation_db[valid], -20 * np.log10(expected), atol=0.12
    )
    np.testing.assert_allclose(r.delay_ms[valid], 3000 / rate, atol=0.12)
    assert np.min(r.coherence[valid]) > 0.98
    assert np.isnan(r.transfer[[0, -1]]).all()
    np.testing.assert_allclose(r.before, n.psd.mean(axis=0))
    np.testing.assert_allclose(r.after, grid(y, rate).psd.mean(axis=0))


def test_gaps_preserve_absolute_window_index_and_identical_support():
    x = np.random.default_rng(123).standard_normal(10000)
    y = x * 0.5
    y[2700] = np.nan
    x[7000] = np.nan
    n = grid(y)
    r = compare(n, x, y)
    starts = n.starts[r.rows]
    for missing in (2700, 7000):
        assert np.all((starts > missing) | (starts + n.size <= missing))
    assert len(starts) == len(n.starts) - 2
    np.testing.assert_allclose(r.before, r.after * 4)
    np.testing.assert_allclose(r.attenuation_db[1:-1], 20 * np.log10(2))
    with pytest.raises(InterruptedError):
        compare(n, x, y, lambda: True)
    with pytest.raises(ValueError):
        compare(n, x, y[1:])


def test_no_extrapolation_across_incoherent_band_or_phase_wrap():
    f = np.arange(80) * 4.0
    h = np.exp(-2j * np.pi * f * 0.012)
    h[30:34] = np.nan
    delay = group_delay(f, h)
    assert np.isnan(delay[28:36]).all()
    assert np.isnan(delay[:2]).all() and np.isnan(delay[-2:]).all()
    np.testing.assert_allclose(delay[np.isfinite(delay)], 12)
    assert np.isfinite(delay).sum() == 68


def test_rejections_keep_only_observed_power():
    rng = np.random.default_rng(1234)
    x = rng.normal(size=30000)
    y = rng.normal(size=len(x))
    n = grid(x)
    r = compare(n, x, y)
    assert np.isfinite(r.power_ratio_db).all() and np.isnan(r.attenuation_db).all()
    assert np.all(r.reasons[1:-1] == "incoherent")
    short = compare(grid(x[:500]), x, y)
    assert (
        np.all(short.reasons == "few_windows")
        and np.isfinite(short.power_ratio_db).all()
    )
    silent = compare(n, x, np.zeros_like(x))
    assert (
        np.all(silent.reasons[1:-1] == "weak") and np.isnan(silent.power_ratio_db).all()
    )
    empty = compare(n, x, np.full_like(x, np.nan))
    assert len(empty.rows) == 0 and np.isnan(empty.before).all()


def test_markers_are_recorded_settings_only():
    session = {"family": "2025.12.x", "fields": {"gyroADC[2]": {"unit": "deg/s"}}}
    assert not gyro_channels("gyroADC[2]", session)
    session["fields"]["gyroUnfilt[2]"] = {"unit": "raw"}
    assert not gyro_channels("gyroADC[2]", session)
    session["fields"]["gyroUnfilt[2]"]["unit"] = "deg/s"
    assert gyro_channels("gyroADC[2]", session) == ("gyroUnfilt[2]", "gyroADC[2]")
    session["parameters"] = resolve(
        {
            "gyro_lpf1_dyn_hz": "100,300",
            "gyro_lpf1_static_hz": "250",
            "gyro_lpf2_static_hz": "600",
            "dyn_notch_count": "0",
            "dyn_notch_min_hz": "50",
            "dyn_notch_max_hz": "450",
            "gyro_notch_hz": "0,360",
            "gyro_notch_cutoff": "0,320",
        },
        session["family"],
    )
    assert [(m.low, m.high) for m in markers(session)] == [
        (100, 300),
        (600, 600),
        (360, 360),
        (320, 320),
    ]
    session["family"] = "unknown"
    assert not markers(session)
