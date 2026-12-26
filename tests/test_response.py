"""T09 and T12. Controlled transfers, support, timing and step identification."""

from dataclasses import replace

import numpy as np
import pytest

from pid_tune.analysis.response import reconstruct, step_metrics, welch, wiener

RATE = 2000
N = 1024


def spectrum(x, y, *, pairs=None, time=None):
    if time is None:
        time = np.arange(len(x)) * 500
    if pairs is None:
        pairs = np.ones(len(x) - 1, dtype=bool)
    return welch(time, x, y, pairs, RATE, first=123)


def test_delay_gain_phase_and_density():
    rng = np.random.default_rng(128)
    x = rng.normal(size=60000)
    y = 0.75 * np.r_[np.zeros(6), x[:-6]]
    s = spectrum(x, y)
    assert s.size == N and len(s.starts) == 116
    assert s.starts[0] == 123 and np.all(np.diff(s.starts) == N // 2)
    assert s.input_psd.sum() * RATE / N == pytest.approx(np.mean(x * x), rel=0.02)
    assert s.accepted.all()
    expected = 0.75 * np.exp(-2j * np.pi * s.frequency * 6 / RATE)
    np.testing.assert_allclose(s.transfer, expected, atol=0.015)
    assert s.coherence.min() > 0.99 and np.angle(s.transfer[10]) < 0
    assert s.votes.min() >= 3


def test_single_window_tone_and_unexcited_bins():
    x = np.arange(N, dtype=float)
    s = spectrum(x, x)
    assert len(s.starts) == 1 and not s.accepted.any()
    assert np.isnan(s.transfer).all() and np.isnan(s.coherence).all()
    assert reconstruct(s).refusal == "few_windows"
    x = np.sin(2 * np.pi * 32 * np.arange(32 * N) / N)
    s = spectrum(x, x)
    assert s.input_psd.sum() * RATE / N == pytest.approx(0.5, abs=0.0001)
    assert s.accepted[32] and not s.accepted[100]
    assert np.isnan(s.transfer[100]) and s.reasons[100] == "weak_input"
    assert reconstruct(s).step is None
    zeros = np.zeros_like(x)
    assert reconstruct(spectrum(zeros, zeros)).refusal == "weak_input"


def test_repeated_blocks_and_incoherent_output():
    rng = np.random.default_rng(12)
    x = rng.normal(size=65536)
    y = x.copy()
    y[: len(x) // 2] *= 0.5
    s = spectrum(x, y)
    assert not s.accepted.any()
    assert "unstable" in s.reasons
    noise = spectrum(x, rng.normal(size=len(x)))
    assert not noise.accepted.any()
    assert "low_coherence" in noise.reasons


def test_windows_never_bridge_exclusions_or_clock_drift():
    x = np.ones(6 * N)
    pairs = np.ones(len(x) - 1, dtype=bool)
    pairs[N - 1] = False
    pairs[2 * N - 1 : 3 * N] = False
    x[4 * N] = np.nan
    time = np.arange(len(x)) * 500
    time[5 * N + 128] += 260
    s = spectrum(x, x, time=time, pairs=pairs)
    assert (s.starts - 123).tolist() == [0, N, 3 * N, 4 * N + 1]
    assert s.rejected_clock == 1
    assert reconstruct(s).refusal == "few_windows"
    assert not len(spectrum(x[:100], x[:100]).starts)
    with pytest.raises(InterruptedError):
        welch(time, x, x, pairs, RATE, cancelled=lambda: True)


def test_known_damped_response_and_dispersion():
    time = np.arange(200) / RATE
    impulse = np.exp(-90 * time) * np.sin(200 * time)
    impulse = np.r_[np.zeros(6), impulse / impulse.sum()]
    x = np.random.default_rng(42).standard_normal(60000)
    y = np.convolve(x, impulse)[: len(x)]
    s = spectrum(x, y)
    r = reconstruct(s)
    assert r.step is not None and not r.refusal
    assert r.blocks.shape == (4, 201)
    np.testing.assert_allclose(r.curve, np.cumsum(impulse)[:201], atol=0.01)
    assert r.step.plateau == pytest.approx(1, abs=0.01)
    assert r.step.overshoot_pct == pytest.approx(
        100 * np.exp(-90 * np.pi / 200), abs=0.5
    )
    assert r.step.rise_ms == pytest.approx(6.74, abs=0.2)
    assert r.step.settling_ms == pytest.approx(41.5, abs=1.5)
    varied = s.block_cross.copy()
    varied[0] *= 1.5
    assert reconstruct(replace(s, block_cross=varied)).refusal == "dispersion"
    accepted = s.accepted.copy()
    accepted[15] = False
    assert reconstruct(replace(s, accepted=accepted)).refusal == "bandwidth"


def test_step_thresholds_plateau_absence_and_regularization():
    ramp = np.minimum(np.arange(101) / 20, 1)
    m = step_metrics(ramp, 1000)
    assert m.rise_ms == pytest.approx(16)
    assert m.settling_ms == 20 and m.overshoot_pct == 0
    assert step_metrics(np.linspace(0, 1, 101), 1000) is None
    assert step_metrics(ramp[:5], 1000) is None
    assert step_metrics(np.ones(101), 1000).rise_ms is None
    power = np.ones(65)
    exact = wiener(
        power, np.exp(-2j * np.pi * np.arange(65) * 4 / 128), regularization=0.25
    )
    np.testing.assert_allclose(exact[:4], 0, atol=1e-12)
    np.testing.assert_allclose(exact[4:], 0.8)
    with pytest.raises(ValueError):
        wiener(power, power, 0)
    with pytest.raises(ValueError):
        wiener(power, np.full(65, np.nan))


def test_common_transfer_keeps_complex_phase_and_exact_shared_support():
    from pid_tune.analysis.response import common_transfer

    x = np.random.default_rng(42).standard_normal(60000)
    a = spectrum(x, x)
    b = spectrum(x, np.r_[0, x[:-1]])
    keep = a.accepted.copy()
    keep[1::2] = False
    sparse = replace(a, accepted=keep)
    freq, h = common_transfer(sparse, b)
    np.testing.assert_array_equal(freq, a.frequency[::2])
    np.testing.assert_array_equal(h[0], a.transfer[::2])
    np.testing.assert_array_equal(h[1], b.transfer[::2])
    assert np.angle(h[1, 10]) < 0
    freq, h = common_transfer(sparse, replace(b, accepted=~keep))
    assert not freq.size and h.shape == (2, 0)
    freq, h = common_transfer(a, replace(b, frequency=b.frequency + 0.001))
    assert not freq.size


def test_coverage_disjoint_and_isolated():
    x = np.random.default_rng(42).standard_normal(N * 16)
    s = spectrum(x, x)
    assert s.first_gap is None and s.continuous_hz == RATE / 2
    assert len(s.regions) == 1
    reasons = s.reasons.copy()
    reasons[2:4] = "unstable"
    reasons[4] = "low_coherence"
    reasons[6:] = "weak_input"
    z = replace(s, reasons=reasons, accepted=reasons == "")
    assert [(r.start, r.stop, r.reason) for r in z.regions] == [
        (0, 2, ""),
        (2, 4, "unstable"),
        (4, 5, "low_coherence"),
        (5, 6, ""),
        (6, len(s.frequency), "weak_input"),
    ]
    assert z.first_gap == 2 and z.continuous_hz == s.frequency[1]
    assert reconstruct(z).refusal == "bandwidth"
    reasons[0] = "unstable"
    assert replace(s, reasons=reasons, accepted=reasons == "").continuous_hz is None


def test_raw_coherence_has_no_effect_on_qualification():
    rng = np.random.default_rng(123)
    x = rng.normal(size=N * 32)
    y = rng.normal(size=x.size)
    s = spectrum(x, y)
    assert np.isfinite(s.raw_coherence).all()
    assert np.all(s.raw_coherence < 0.8)
    assert not s.accepted.any() and np.isnan(s.coherence).all()
    assert np.isnan(spectrum(x, np.zeros_like(x)).raw_coherence).all()
    assert np.isnan(spectrum(x[:N], x[:N]).raw_coherence).all()


def test_nominal_duration_counts_overlap_once():
    x = np.arange(N * 6, dtype=float)
    pairs = np.ones(len(x) - 1, bool)
    pairs[2 * N : 3 * N] = False
    s = spectrum(x, x, pairs=pairs)
    assert len(s.starts) == 8
    assert s.covered_seconds == 5 * N / RATE
    assert spectrum(x[:3], x[:3]).covered_seconds == 0
