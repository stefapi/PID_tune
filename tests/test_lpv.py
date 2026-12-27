import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import lpv

    return lpv


def test_continuous_weights(model):
    bank = SimpleNamespace(x=np.arange(3)[:, None], labels=np.arange(3))
    x = np.array([-2, 0, 0.5, 1, 1.5, 2, 4])[:, None]
    w = model.weights(bank, x, True)
    np.testing.assert_allclose(w[[0, 1, 3, 5, 6]], np.eye(3)[[0, 0, 1, 2, 2]])
    np.testing.assert_allclose(w[[2, 4]], [[0.5, 0.5, 0], [0, 0.5, 0.5]])
    np.testing.assert_allclose(w.sum(1), 1)


def test_matrix_feedback(model):
    from joint_loop import Loop

    rng = np.random.default_rng(42)
    g = rng.normal(size=(6, 3, 3)) * 0.1j
    pid = rng.random((3, 3, 6))
    ff = rng.random((3, 6))
    ratio = rng.uniform(0.8, 1.2, (3, 3))
    loop = Loop(g, pid, ff)
    h, u, _ = model.close(g[None], pid[None], ff[None], ratio, True)
    y, v = loop.predict(ratio)
    np.testing.assert_allclose(h[0], y)
    np.testing.assert_allclose(u[0], v)
    np.testing.assert_allclose(
        model.close(g[None], pid[None], ff[None], ratio)[0][0], loop.chirp(ratio)
    )


def test_grid_and_robust_veto(model, monkeypatch):
    base = np.array([[26, 42, 8], [46, 78, 13], [50, 80, 0]])
    for target in model.grid(base):
        assert np.array_equal(target[2], base[2])
        assert not np.array_equal(target, base)
        assert np.isfinite(model.ratios(base, target)).all()
    target = base.copy()
    target[2, 2] = 1
    with pytest.raises(ValueError):
        model.ratios(base, target)
    baseline = np.ones((5, 3)), np.ones((5, 3)), np.ones(5)
    error = baseline[0] * 0.98
    monkeypatch.setattr(model, "metrics", lambda *_: (error, *baseline[1:]))
    assert model.assess(None, baseline, None)["passes"]
    error[4, 0] = 1.01
    result = model.assess(None, baseline, None)
    assert result["median"] > 0 and not result["passes"]


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_corpus(model):
    from study_lpv import FILES, study
    from study_physical import read

    results = study()
    assert list(map(len, results)) == [84, 72, 18, 182, 7, 6]
    local, changes, _, grid, validation, transfer = results
    for result, reference, fields in [
        (local, "regime_local", ["gyro", "motor"]),
        (changes, "regime_changes", ["delta_error"]),
    ]:
        actual = [r for r in result if r["method"] == "local"]
        expected = [r for r in read(reference) if r["method"] == "local"]
        for a, b in zip(actual, expected, strict=True):
            for field in fields:
                assert a[field] == pytest.approx(float(b[field]), abs=1e-7)
    for row in validation:
        choices = [r for r in grid if r["flight"] == row["flight"] and r["passes"]]
        assert row["selected"] == bool(choices)
        if choices:
            winner = max(choices, key=lambda r: (r["worst"], -r["effort"]))
            assert winner["selected"] and row["candidate"] == winner["candidate"]
        else:
            assert row["candidate"] == row["source"]
    for row in transfer:
        assert row["source"] != row["witness"]
        assert any(
            r["flight"] == row["source"]
            and r["selected"]
            and r["candidate"] == row["candidate"]
            for r in grid
        )
    for name, rows in zip(FILES, results, strict=True):
        for saved, row in zip(read(name), rows, strict=True):
            for k, v in row.items():
                if isinstance(v, str):
                    assert saved[k] == v
                else:
                    assert v == pytest.approx(float(saved[k]), abs=1e-7)


def test_review(model):
    from study_lpv import review

    row = {"flight": "source", "selected": 1, "passes": 1, "worst_low": 0.2}
    assert review(row, [])["reasons"] == "no_witness"
    witness = {"source": "source", "passes": 1, "worst_low": 0.1}
    assert review(row, [witness])["qualified"]
    assert review(row, [{**witness, "worst_low": -1}])["reasons"] == "transfer_low_band"
