import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import pareto

    return pareto


def test_front_keeps_tradeoffs_and_ties(model):
    points = [[0, 0], [1, -1], [-1, 1], [1, -1], [-1, -1], [9, 9], [np.nan, 8]]
    ok = [True] * 5 + [False, True]
    np.testing.assert_array_equal(model.front(points, ok), [1, 1, 1, 1, 0, 0, 0])
    assert not model.front(points, [False] * 7).any()


def test_grouping_preserves_the_worst_criterion(model):
    v = np.array([[0.0] * 8, [1, 2, -1, 1, -1, 0.3, 1, 1]])
    x = model.grouped(v)
    np.testing.assert_allclose(x[1], [-0.5, -1, 0.5])
    np.testing.assert_array_equal(model.front(x, [True, True]), [True, True])


def test_preferences_include_incumbent(model):
    values = np.zeros((4, 8))
    values[1, :2] = 1
    values[2, 6:] = 2
    values[3, :2] = 5
    values[3, 4] = -1.1
    assert model.representatives(values, model.front(values, [True] * 4)) == {
        "balanced": 2,
        "tracking": 1,
        "quiet": 2,
    }
    assert set(model.representatives(values, np.zeros(4, bool)).values()) == {0}


def test_step_interpolation_and_failure(model):
    response = np.ones((2, 500))
    response[0, :4] = [0, 0.8, 1.0, 1.2]
    response[1] = 0
    rise, peak, tail = model.step_metrics(response, 1000)
    assert rise[0] == pytest.approx(1.5)
    assert np.isnan(rise[1])
    np.testing.assert_allclose(peak, [20, 0])
    np.testing.assert_allclose(tail, [0, 100])


def test_unit_step_and_noise(model):
    from propulsion import Model

    m = Model(
        1000,
        0.1,
        0.02,
        0.01,
        40000,
        3,
        (1.0, 12.0, 0.005),
        (0.5, 0.5),
        0.002,
        (-1.0, 1.0, -1.0, 1.0),
        1,
        1,
        1,
    )
    scales = np.array([[1.0, 1.0, 1.0], [1, 1, 0.95]])
    metrics = model.dynamics(m, scales)
    np.testing.assert_allclose(metrics[0], 0, atol=1e-10)
    assert metrics[1, 3] > 0
    hz = np.arange(30, 61)
    g, h = m.transfer(hz)
    c = 1 + 12 / (1000 * (1 - np.exp(-2j * np.pi * hz / 1000)))
    # H/C = G/(1+G K), so K/(1+G K) = (1-H/(G C))/G.
    expected = np.sqrt(np.mean(abs((1 - h / (g * c)) / g) ** 2))
    assert model.noise_gain(m, scales)[0] == pytest.approx(expected)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_front(model):
    from study_pareto import study

    rows = list(study())
    assert len(rows) == 171
    assert sum(r["v10"] and r["candidate"] != 0 for r in rows) == 0
    assert any(r["front"] and r["candidate"] for r in rows)
    for r in rows:
        if r["candidate"] and r["preferences"]:
            assert r["front"]
        if r["front"]:
            assert r["feasible"] and r["clip_pp"] <= 0 and r["dterm"] >= -2.00001
        assert ("test_budget" in r) == bool(r["front"] and r["candidate"])
