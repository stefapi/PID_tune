import csv
import os
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import uncertainty

    return uncertainty


def test_weights_bounded_and_scale_invariant(model):
    levels = np.array([0.0, 2.0, 3.0, 4.0, 100.0])
    w = model.adaptive_weights(levels)
    np.testing.assert_allclose(w, [4, 4, 1, 0.25, 0.25])
    np.testing.assert_allclose(w, model.adaptive_weights(levels + 10))
    assert np.all(model.adaptive_weights(np.ones(6)) == 1)


def test_weighted_fit_equivalent_to_repeated_windows(model):
    from propulsion import Model

    signs = (-1, -1, 1, 1)
    m = Model(
        1000,
        0.1,
        0.02,
        0.01,
        1000,
        3,
        (1.0, 12.0, 0.005),
        (0.5, 0.5),
        0,
        signs,
        1,
        1,
        1,
    )
    b = np.zeros((14, 3, 1024))
    t = np.arange(1024)
    b[10:14] = 1000 + 100 * np.asarray(signs)[:, None, None] * np.sin(0.12 * t)
    b[1] = np.array([1.0, 1.0, 6.0])[:, None] * -np.cos(0.12 * (t - 2))
    w = np.array([4, 4, 1])
    fit = model.refit(m, b, "roll", w)
    repeated = model.refit(m, np.repeat(b, w, axis=1), "roll")
    np.testing.assert_allclose(fit.weights, repeated.weights)
    assert fit.model.acceleration < model.refit(m, b, "roll").model.acceleration
    for bad in ([1, 1], [1, 1, 0], [1, np.nan, 1]):
        with pytest.raises(ValueError, match="invalid window weights"):
            model.refit(m, b, "roll", bad)


def test_block_calibration(model, monkeypatch):
    groups = np.array([0, 0, 1, 2, 3])
    assert model.calibrate(None, None, groups[:4]) is None
    monkeypatch.setattr(model, "residual", lambda body, b: (None, None))
    monkeypatch.setattr(model, "amplitude", lambda error, n: np.expm1([1, 5, 3, 2, 4]))
    b = np.zeros((1, 5, 10))
    prediction = np.array([0.0, 4.0, 1.0, 1.0, 3.0])
    np.testing.assert_allclose(
        model.calibration_offsets(None, prediction, b, groups), [5, 2]
    )
    result = model.score_uncertainty(
        None, b, groups, prediction, prediction, 1, [4, 1.5]
    )
    assert result["adaptive_covered"] == 3 and result["fixed_covered"] == 3


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_windows(model):
    from study_uncertainty import study

    def key(r):
        return r["source"], r["target"], r["axis"]

    with (ROOT / "data/reference/coupled.csv").open() as f:
        baseline = {key(r): r for r in csv.DictReader(f) if r["variant"] == "v4"}
    rows = list(study())
    assert len(rows) == len(baseline) == 44
    assert {key(r) for r in rows} == baseline.keys()
    for r in rows:
        old = baseline[key(r)]
        assert r["v4"] == pytest.approx(float(old["error"]), abs=0.00051)
        if old["cv"]:
            assert r["cv_v4"] == pytest.approx(float(old["cv"]), abs=0.00051)
        if old["rmse"]:
            assert r["rmse_baseline"] == pytest.approx(float(old["rmse"]), abs=0.00051)
        assert 1 <= r["effective"] <= r["train"]
        for v in ("v4", "v6"):
            k = v + "_adaptive_covered"
            assert (k in r) == (r["calibration"] >= 4)
            if k in r:
                assert 0 <= r[k] <= r["groups"]


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_export_matches_calibration_and_weights(model):
    from study_uncertainty import study

    with (ROOT / "data/reference/uncertainty.csv").open() as f:
        scores = {
            (r["source"], r["axis"]): r
            for r in csv.DictReader(f)
            if r["source"] == r["target"]
        }
    details = list(study(details=True))
    for key, score in scores.items():
        subset = [r for r in details if (r["source"], r["axis"]) == key]
        w = np.array([r["weight"] for r in subset if r["role"] == "train"])
        assert len(w) == int(score["train"])
        assert w.sum() ** 2 / (w @ w) == pytest.approx(float(score["effective"]))
        assert all(r["weight"] == "" for r in subset if r["role"] != "train")
        test = [r for r in subset if r["role"] == "test"]
        assert len(test) == int(score["windows"])
        if score["v6_adaptive_covered"]:
            failed = {r["block"] for r in test if r["v6_observed"] > r["v6_upper"]}
            assert int(score["groups"]) - len(failed) == int(
                score["v6_adaptive_covered"]
            )
        else:
            assert all("v6_upper" not in r for r in test)
