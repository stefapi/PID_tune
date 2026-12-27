import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import differential

    return differential


def test_reclosed_pid_and_derivatives(model):
    hz = np.arange(6, 61, 2)
    s = 2j * np.pi * hz
    g = 140 * np.exp(-0.002 * s) / (s * (1 + 0.007 * s))
    p, i, d = 1.1, 12 / s, 0.004 * s / (1 + 0.002 * s)
    rng = np.random.default_rng(42)
    r = rng.normal(size=(30, len(hz)))
    f = 0.002 * s * r + rng.normal(size=r.shape) * 0.1
    y = g * ((p + i) * r + f) / (1 + g * (p + i + d))
    signals = np.stack([r, y, p * (r - y), i * (r - y), -d * y, f])

    def response(k):
        c = k[0] * p + k[1] * i
        return g * c / (1 + g * (c + k[2] * d))

    base = response(np.ones(3))
    fit = model.identify(signals, np.arange(len(r)))
    for loop in [fit.main, fit.iv]:
        np.testing.assert_allclose(loop.injection, base)
        for j in range(3):
            step = np.eye(3)[j] * 1e-5
            derivative = (response(1 + step) - response(1 - step)) / 2e-5
            np.testing.assert_allclose(loop.jacobian()[j], derivative, atol=1e-9)
        np.testing.assert_array_equal(loop.variation([1, 1, 1]), np.zeros(len(hz)))
        scale = [0.8, 1.3, 2.1]
        np.testing.assert_allclose(loop.variation(scale), response(scale) - base)
        with pytest.raises(ValueError):
            loop.variation([1, 0, 1])


def test_singular_bins_and_missing_excitation(model):
    x = np.ones(6, complex)
    loop = model.Loop(x, 0 * x, x, x, np.ones(6))
    assert np.isnan(loop.variation([1, 1, 0.01])).all()
    with pytest.raises(ValueError, match="few blocks"):
        model.identify(np.ones((6, 12, 6)), np.arange(12) % 4)
    empty = model.fit(np.zeros((6, 12, 6), complex))
    with pytest.raises(ValueError, match="unexcited"):
        model.smooth(empty, np.ones((1, 6)))


def test_regularisation_and_consensus(model):
    curves = model.family(np.arange(6, 61, 2))
    h = curves[1300]
    x = np.ones_like(h)
    loop = model.Loop(x, 0 * x, x, h, np.ones(len(x)))
    np.testing.assert_allclose(model.smooth(loop, curves).injection, h)
    estimates = [h * k for k in (1, 1, 1.1, 0.9, 200)]
    np.testing.assert_allclose(estimates[model.medoid_index(estimates)], h)
    estimates[0] = h * np.nan
    assert model.medoid_index(estimates) is not None
    estimates[1] = h * np.nan
    assert model.medoid_index(estimates) is None


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_differential(model):
    from study_differential import study

    rows = list(study())
    same = [r for r in rows if r["source"] == r["target"]]
    changed = [r for r in rows if r["changed"]]
    controls = [r for r in rows if not r["changed"] and r["source"] != r["target"]]
    assert (len(same), len(changed), len(controls)) == (20, 8, 4)
    assert sum(r["train"] for r in same) == 2096
    assert all(r["policy"] == 100 and r["consensus"] == 100 for r in controls)
    for r in changed:
        assert r["bins"] == (25 if r["axis"] == "roll" else 28)
        if r["abstain"]:
            assert r["policy"] == 100
        assert np.isfinite(r["consensus"])
        assert np.isfinite(r["observed_tracking_pct"])
    assert sum(r["policy"] < 100 for r in changed) >= 5
    assert np.median([r["consensus"] for r in changed]) < 100
