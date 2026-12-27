import os
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import forecast

    return forecast


def test_regimes_use_history(model):
    b = np.zeros((36, 5, 220))
    b[21, 1, 200] = 15
    b[21, 2, 160] = 15
    b[21, 3, 200] = 220
    b[20, 4, 120] = 10
    b[21, 4, 195] = 12
    b[:, :, 201:] = 999
    np.testing.assert_array_equal(
        model.classify(b, np.array([200]), 2000).ravel(), np.arange(5)
    )


def test_innovation_maturity_and_reset(model):
    y = np.zeros((3, 2, 5))
    p = y.copy()
    p[1, 0, 1] = 10
    p[0, 0, -1] = 2
    r = model.innovations(y, p, 0.005)
    assert not r[..., :2].any() and not r[:, :, 1].any()
    assert r[0, 1, 0, 2] == -10
    assert r[1, 1, 0, 2] < r[2, 1, 0, 2] < 0
    assert r[1, 1, 0, 2] < r[1, 1, 0, 3] < 0


def test_group_gate_and_small_regime(model):
    from study_forecast import qualify

    e = np.ones((2, 4, 3, 12))
    e[-1, ..., :10] = 0
    e[-1, ..., 10:] = 1.01
    _, _, ok = qualify(e, np.array([1] * 10 + [2, 3]))
    assert not ok.any()
    _, _, ok = qualify(e, np.repeat([1, 2, 3], 4))
    assert ok.all()
    assert not qualify(e, np.repeat([1, 2], 6))[2].any()
    rng = np.random.default_rng(42)
    s = model.Samples(
        np.zeros(180, int),
        np.repeat([1, 2], 90),
        rng.normal(size=(4, 3, 180)),
        rng.normal(size=(4, 3, 180)),
        rng.normal(size=(9, 3, 180)),
        rng.normal(size=(3, 3, 180)),
        rng.normal(size=(4, 3, 180)),
    )
    p = model.Predictor.fit(s)
    assert not p.support.any()
    out = p.predict(s)
    np.testing.assert_allclose(out[-1], out[-2])


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_no_future_signals(model):
    from study_forecast import learn, load

    f = next(load(battery=True))
    m, predictor = learn(f)
    b = f.b[:, :1].copy()
    mask = np.array([True])

    def predict():
        s = model.samples(replace(f, b=b, groups=f.groups[:1]), m, mask)
        return predictor.predict(s), s.target

    original, y = predict()
    # Corrupt every channel strictly after the eleventh forecast origin.
    start = max(5 * round(0.02 * f.rate), round(0.1 * f.rate))
    cut = start + 10 * round(0.005 * f.rate)
    b[:, :, cut + 1 :] *= 0.5
    b[21:24, :, cut + 1 :] += 20
    altered, other = predict()
    np.testing.assert_allclose(
        original[..., :11], altered[..., :11], rtol=0, atol=1e-10
    )
    assert not np.allclose(y[..., 10], other[..., 10])


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_forecast_corpus(model):
    from study_forecast import read, study

    decisions, detailed, regimes = study()
    assert len(decisions) == 10 and len(detailed) == 240
    for row in decisions:
        if row["mode"] == "transfer":
            assert row["flight"] not in row["sources"].split()
        assert row["accepted"] == row["hybrid"] * row["physical"]
    for name, rows in zip(
        ("forecast_gate", "forecast", "regime_forecast"),
        (decisions, detailed, regimes),
        strict=True,
    ):
        for saved, row in zip(read(name), rows, strict=True):
            for key, value in row.items():
                if isinstance(value, (float, np.floating)):
                    assert value == pytest.approx(float(saved[key]), abs=1e-6)
                else:
                    assert str(value) == saved[key]
