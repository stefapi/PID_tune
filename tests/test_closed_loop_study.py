"""Research bench invariants. No calibration or flight advice."""

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def bench(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import study_closed_loop

    return study_closed_loop


def synthetic(reaction):
    # Independent random spectra of pilot intention and external disturbance.
    rng = np.random.default_rng(42)
    a, v = rng.normal(size=(2, 4096, 10))
    s = 2j * np.pi * np.arange(5, 55, 5)
    plant = 100 * np.exp(-0.002 * s) / (s * (1 + 0.006 * s))
    p, i, d, f = 1.1, 10 / s, 0.004 * s / (1 + 0.002 * s), 0.002 * s
    r = a - reaction * v
    y = (plant * (p + i + f) * r + v) / (1 + plant * (p + i + d))
    return (
        np.stack([r, y, p * (r - y), i * (r - y), -d * y, f * r]),
        plant,
        (p, i, d, f),
    )


def test_closed_loop_bias(bench):
    fft, g, _ = synthetic(0)
    _, iv, direct, _ = bench.moments(fft)
    assert np.median(abs(iv / g - 1)) < 0.05
    assert np.median(abs(direct / g - 1)) > 0.3
    correlated, _, _ = synthetic(0.8)
    assert np.median(abs(bench.moments(correlated)[1] / g - 1)) > 0.3


def test_reclose_changed_pid(bench):
    fft, g, (p, i, d, f) = synthetic(0)
    r = fft[0]
    y = g * (p + i + f) * r / (1 + g * (p + i + d))
    t = bench.moments(np.stack([r, y, p * (r - y), i * (r - y), -d * y, f * r]))[0]
    for kp, ki, kd in [(1, 1, 1), (1.2, 0.8, 1.3)]:
        c = kp * p + ki * i
        expected = g * c / (1 + g * (c + kd * d))
        np.testing.assert_allclose(bench.predict(t, (kp, ki, kd)), expected)
    assert np.isnan(bench.predict(t * 0, (1, 1, 1))).all()


def test_no_chirp_or_clipping_in_fit(bench):
    n = 24000
    rng = np.random.default_rng(12)
    signals = rng.normal(size=(6, n))
    margin = np.ones(n)
    margin[14000:16000] = 0
    data = SimpleNamespace(
        session={
            "free_flight_ranges": [[0, 8000], [12000, n]],
            "flight_segments": [],
            "measured_hz": 1000,
        },
        values={"motorMargin": margin},
        time=np.arange(n) * 1000,
    )
    a = bench.free(data, signals)
    signals[:, 8000:12000] *= 1e5
    signals[:, 14000:16000] *= 1e5
    b = bench.free(data, signals)
    assert a["windows"] > 12
    np.testing.assert_equal(a["terms"], b["terms"])


def test_structured_identification_and_scoring(bench):
    freq = np.arange(5, 61)
    params = (112.0, 0.008, 0.0025)
    g = bench.plant(freq, params)
    s = 2j * np.pi * freq
    p, i, d = 1.2, 12 / s, 0.006 * s
    h = g * (p + i) / (1 + g * (p + i + d))
    terms = (h, p * (1 - h), i * (1 - h), -d * h, np.zeros_like(h))
    np.testing.assert_allclose(bench.fit_plant(freq, terms, np.ones_like(freq)), params)
    np.testing.assert_allclose(bench.close_loop(g, (p, i, d), (1, 1, 1)), h)
    b = bench.close_loop(g, (p, i, d), (1.2, 1.1, 0.8))
    mask = freq < 50
    assert bench.delta_score(h, b, h, h, mask) == 100
    assert bench.delta_score(h, b, h, b, mask) == 0
    assert bench.delta_score(h, h, h, b, mask) == ""


def test_time_domain_counterfactual(bench):
    # Independent recursive simulator. Compare periodic steady states after warmup.
    n = 1024
    rng = np.random.default_rng(42)
    reference = np.tile(rng.normal(size=n), 16)

    def simulate(kp, ki, kd, ff):
        y, p, i, d, f, u = np.zeros((6, len(reference)))
        for k, r in enumerate(reference):
            y[k] = 0.91 * y[k - 1] + 0.08 * u[k - 3]
            p[k] = kp * 1.1 * (r - y[k])
            i[k] = i[k - 1] + ki * 0.02 * (r - y[k])
            d[k] = 0.45 * d[k - 1] - kd * 1.6 * (y[k] - y[k - 1])
            f[k] = ff * (r - reference[k - 1])
            u[k] = p[k] + i[k] + d[k] + f[k]
        return np.fft.rfft(np.stack([reference, y, p, i, d, f])[:, -n:])[:, None, 1:100]

    a = simulate(1, 1, 1, 0.5)
    terms = bench.moments(a)[0]
    for factors in [(1.2, 1, 1), (1, 0.9, 1), (1, 1, 1.3), (0.85, 1.15, 0.75)]:
        b = simulate(*factors, 0)
        expected = bench.project(b[0], b[1])
        np.testing.assert_allclose(bench.predict(terms, factors), expected, atol=1e-8)
