import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import aerodynamics

    return aerodynamics


def test_separate_reaction(model):
    rng = np.random.default_rng(42)
    spin = rng.normal(size=(6, 150))
    d = model.reaction(spin, 1000, 4)
    a = rng.normal(size=d.shape)
    delay, gain, inertia = model.yaw_fit(a, spin, 3 * a + 0.02 * d, 1000, 1)
    assert delay == 4
    np.testing.assert_allclose([gain, inertia], [3, 0.02])


def test_past_context(model):
    rng = np.random.default_rng(37)
    b = rng.normal(size=(36, 1, 80))
    x = model.design(b, 1000, 1)
    # Differences remove within-window centering. An impulse at k+1 cannot
    # affect increments starting at or before k.
    b[21, :, 31:] += 30
    y = model.design(b, 1000, 1)
    np.testing.assert_allclose(np.diff(x[..., :23]), np.diff(y[..., :23]), atol=1e-10)
    assert not np.allclose(np.diff(x), np.diff(y))


def test_weighted_selection(model):
    scores = np.zeros((4, 3, 6))
    scores[:, :, 3] = [0, 0.4, 0.7]
    scores[-1, 2, 0] = -3
    equal = np.full(4, 0.25)
    w = model.probabilities([[1], [1], [1], [0.5]])
    assert w[-1] > 0.25
    assert model.decision([scores], [equal])[0] == 2
    assert model.decision([scores], [w])[0] == 1
    assert model.decision([scores, scores], [equal, w])[0] == 1
    scores[-1, 2, 0] = -5
    assert model.decision([scores], [equal])[0] == 1
    with pytest.raises(ValueError):
        model.probabilities([[np.nan]])


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_corpus(model):
    from quad import simulate
    from study_aerodynamics import load, prepare, read, study

    f = next(load(battery=True))
    m = prepare(f)[0][0]
    b = f.b[:, :3]
    tracking, effort, _ = simulate(m, b, f.rate, f.h, f.ctrl, f.pid, f.pid[None])
    tail = round(0.1 * f.rate)
    for expected, observed in ((b[14:17] - b[21:24], tracking), (b[27:30], effort)):
        np.testing.assert_allclose(
            np.sqrt((expected[..., tail:] ** 2).mean((1, 2))), observed[0], rtol=1e-8
        )
    rows, angular, weights = study()
    assert (len(rows), len(angular), len(weights)) == (40, 21, 28)
    for r in rows:
        if r["mode"] == "transfer":
            assert r["flight"] not in r["sources"].split()
        if r["method"] == "weighted" and r["passed"] != "":
            assert r["selection_mass"] >= 0.75 - 1e-12
    for name, data in zip(
        ("aerodynamics", "angular", "weights"), (rows, angular, weights), strict=True
    ):
        for saved, row in zip(read(name), data, strict=True):
            for key, value in row.items():
                if isinstance(value, (float, np.floating)):
                    assert value == pytest.approx(float(saved[key]), abs=1e-6)
                else:
                    assert str(value) == saved[key]


def test_bounded_context(model):
    b = np.ones((36, 1, 80))
    b[21, 0, 40] = 1e200
    with np.errstate(over="raise"):
        x = model.design(b, 1000, 1, np.array([100.0, 200.0, 300.0]))
    assert np.isfinite(x).all()
