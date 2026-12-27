import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import instrumental

    return instrumental


def test_instruments_correct_feedback_bias(model):
    # Orthogonal instrument and disturbance, but the control reacts to both.
    z = np.eye(6, dtype=complex)[None, :3]
    disturbance = np.eye(6, dtype=complex)[None, 3:]
    u = z - 0.6 * disturbance
    g = np.array([[[1 + 0.1j, 0.2j, 0.03], [-0.15, 0.7, 0.1j], [0, 0.2, 1.3]]])
    y = g @ u + disturbance
    prior = np.zeros_like(g)
    direct, _ = model.estimate(u, y, u, prior, joint=True, ridge=0)
    iv, _ = model.estimate(u, y, z, prior, joint=True, ridge=0)
    np.testing.assert_allclose(iv, g)
    assert np.linalg.norm(direct - g) > 0.5
    diagonal, _ = model.estimate(u, y, z, prior, joint=False, ridge=0)
    np.testing.assert_allclose(diagonal, g * np.eye(3))
    fallback, sv = model.estimate(u, y, z * 0, g, joint=True)
    np.testing.assert_allclose(fallback, g)
    assert not sv.any()


def test_feedback_matrix(model):
    g = np.array([[[1.0, 0.2, 0], [0.4, 1.0, 0], [0, 0, 0.7]]])
    coeff = np.ones((3, 3, 1))
    ratio = np.ones((3, 3))
    h = model.reclose(g, coeff, ratio)
    np.testing.assert_allclose((np.eye(3) + g * 3) @ h, g * 2)
    ratio[0, 0] = 0.6
    changed = model.reclose(g, coeff, ratio)
    assert changed[0, 1, 1] != h[0, 1, 1]
    assert changed[0, 2, 2] == h[0, 2, 2]


def test_complex_estimate_is_unit_invariant(model):
    rng = np.random.default_rng(42)
    x = rng.normal(size=(6, 3, 31)) + 1j * rng.normal(size=(6, 3, 31))
    y = rng.normal(size=x.shape)
    prior = np.zeros((6, 3, 3))
    a, _ = model.estimate(x, y, x, prior, joint=True)
    scales = np.array([0.01, 2, 50])
    b, _ = model.estimate(x * scales[None, :, None], y, x, prior, joint=True)
    np.testing.assert_allclose(a, b * scales)
    with pytest.raises(ValueError):
        model.estimate(x * 0, y, x, prior, joint=True)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_corpus(model):
    from study_instrumental import read, study

    results = study()
    gates, _errors, _coupling, changes, cross = results
    assert list(map(len, results)) == [40, 960, 84, 72, 18]
    assert sum(r["changed"] for r in changes) == 32
    for r in gates:
        if r["mode"] == "transfer":
            assert r["flight"] not in r["sources"].split()
    for r in changes:
        if r["method"] in ("iv", "direct") and not r["changed"]:
            assert abs(r["predicted_delta_rms"]) < 1e-10
    for r in cross:
        assert r["direct"] == pytest.approx(100.0)
    names = (
        "instrumental_gate",
        "instrumental",
        "coupling",
        "counterfactual",
        "cross_axis",
    )
    for name, rows in zip(names, results, strict=True):
        for saved, row in zip(read(name), rows, strict=True):
            for key, value in row.items():
                if isinstance(value, (float, np.floating)):
                    assert value == pytest.approx(float(saved[key]), abs=1e-7)
                else:
                    assert str(value) == saved[key]
