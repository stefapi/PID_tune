import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import flight_risk

    return flight_risk


def test_bootstrap_groups(model):
    g = np.array([5, 1, 1, 5, 8])
    w = model.bootstrap(g, 100, 7)
    np.testing.assert_array_equal(w, model.bootstrap(g, 100, 7))
    np.testing.assert_allclose(w.sum(1), 1)
    np.testing.assert_array_equal(w[:, 0], w[:, 3])
    np.testing.assert_array_equal(w[:, 1], w[:, 2])
    with pytest.raises(ValueError):
        model.bootstrap([1, 1], 10, 0)


def test_motor_regime(model):
    blocks = np.zeros((14, 3, 100))
    blocks[6:10] = np.array([10, 30, 50])[None, :, None]
    r = model.Regimes(30, (), None)
    np.testing.assert_array_equal(r.labels(blocks), [0, 0, 1])


def test_paired_saturation_and_benefit(model):
    x = np.ones((3, 2, 2, 2))
    x[1] = 0
    x[0, :, 1] = 0.99**2
    x[1, 1, 1, 0] = 0.001
    v = np.zeros((2, 8))
    v[1, 1] = 1
    risk, rates = model.simulate(x, np.eye(2), v, np.ones(2, bool), np.zeros((2, 4)))
    np.testing.assert_array_equal(risk, [0, 0.5])
    np.testing.assert_array_equal(rates["tracking"], [0, 0.5])
    x[1, :, 0, 0] = 0.001
    risk, rates = model.simulate(
        x, np.eye(2), v, np.array([True, False]), np.zeros((2, 4))
    )
    assert not risk.any()
    assert not rates["tracking"].any()


def test_choice(model):
    from study_risk import choose

    eligible = np.array([False, True, True, True])
    u = np.array([0, 2, 1, 3])
    risk = np.array([0, 0.051, 0.05, 0])
    prob = np.array([0, 0.75, 0.65, 0.649])
    assert choose(eligible, u, risk, prob) == 2
    assert choose(eligible, u, risk, prob - 0.1) == 0


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_decisions(model):
    from study_risk import study

    rows = list(study())
    selected = [r for r in rows if r["selected"]]
    assert len(selected) == 135
    assert (
        len({(r["target"], r["axis"], r["version"], r["preference"]) for r in selected})
        == 135
    )
    for r in rows:
        if "clip_risk" in r:
            assert 0.25 <= r["benefit_probability"] <= 0.75
            assert 0 <= r["clip_risk"] <= 1
            if r["selected"]:
                assert (
                    r["baseline_valid"]
                    and r["clip_risk"] <= 0.05
                    and r["benefit_probability"] >= 0.65
                    and r["utility"] > 0
                )
        if r["candidate"]:
            assert r["beneficial"] == int(r["test_budget"] and r["test_utility"] > 0)
    import csv

    path = Path(__file__).resolve().parents[1] / "data/reference/risk.csv"
    with path.open(newline="") as stream:
        for expected, actual in zip(csv.DictReader(stream), rows, strict=True):
            for key, value in expected.items():
                if not value:
                    assert key not in actual or not np.isfinite(actual[key])
                elif isinstance(actual[key], str):
                    assert actual[key] == value
                else:
                    assert actual[key] == pytest.approx(float(value), abs=0.00000051)


def test_headroom(model):
    b = np.zeros((14, 1, 3))
    b[6:10, :, :] = np.arange(4)[:, None, None] * 20 + 10
    for direction in [-1, 1]:
        m = model.headroom_stress(b, direction)[6:10]
        np.testing.assert_allclose(np.diff(m, axis=0), 20)
        assert m.min() == (5 if direction < 0 else 25)
        assert m.max() == (65 if direction < 0 else 85)
    assert b[6:10].min() == 10
