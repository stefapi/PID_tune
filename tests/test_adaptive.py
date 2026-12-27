import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import adaptive

    return adaptive


def test_first_stage_and_weights(model):
    r = np.ones((4, 3, 7), complex)
    u = 2j * r
    np.testing.assert_allclose(model.skill(u, model.predict_motor(r, u, r)), 1)
    np.testing.assert_allclose(model.skill(u, model.predict_motor(0 * r, u, r)), 0)
    loss = np.ones((5, 4, 3))
    loss[1] = 0
    score = np.zeros((4, 3))
    score[2] = 1
    w = model.weights(loss, score)
    np.testing.assert_allclose(w.sum(0), 1)
    assert (w[1, 2] > 0.99).all()
    assert not w[[1, 3], 0].any()
    with pytest.raises(ValueError, match="three temporal groups"):
        model.fit(None, [0, 1], 2000)


def test_separate_delays(model):
    hz = np.arange(6, 82, 2)

    def truth(f):
        q = np.exp(-2j * np.pi * f / 2000)
        h = np.zeros((len(f), 3, 3), complex)
        h[:, 0, 2] = -0.3 * q**7
        pole = np.exp(-0.05)
        h[:, 2, 1] = 0.2 * q**3 * (1 - pole) / (1 - pole * q)
        return h

    target = hz[:25] * 0.999
    h, d, t = model.delayed(hz, truth(hz), np.ones((len(hz), 3)), 2000, target)
    assert d[0, 2] == 7 and d[2, 1] == 3 and t[2, 1] == 10
    np.testing.assert_allclose(h, truth(target), atol=1e-9)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_corpus(model):
    from study_adaptive import FILES, study
    from study_physical import read

    results = study()
    assert list(map(len, results)) == [21, 798, 42, 144, 18]
    _, weights, paths, changes, _ = results
    for row in weights:
        for prefix, names in [("", model.BASE), ("physical_", model.METHODS)]:
            assert sum(row[prefix + k] for k in names) == pytest.approx(1)
            if row["skill"] < 0.1:
                assert row[prefix + "iv"] == row[prefix + "mimo_iv"] == 0
    for row in paths:
        if row["kept"]:
            assert row["agreement"] >= 0.75 and row["min_gain"] > 0
    baseline = [r for r in changes if r["method"] in model.METHODS]
    for row, saved in zip(baseline, read("counterfactual"), strict=True):
        assert row["delta_error"] == pytest.approx(
            float(saved["delta_error"]), abs=1e-7
        )
    for name, rows in zip(FILES, results, strict=True):
        for saved, row in zip(read(name), rows, strict=True):
            for key, v in row.items():
                if isinstance(v, str):
                    assert saved[key] == v
                else:
                    assert v == pytest.approx(float(saved[key]), abs=1e-7)
