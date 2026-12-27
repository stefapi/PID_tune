import os
from itertools import product
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import multiband

    return multiband


def test_band_veto(model):
    masks = model.bands(np.array([5, 20, 21, 40, 41, 60]))
    np.testing.assert_array_equal(np.stack(masks).sum(0), 1)
    assert all(mask.sum() == 2 for mask in masks)
    good = [1, 0.2, 0.1, 0.1, 0, 1, 1]
    assert model.summarize([good])["passes"]
    for index, value in [
        (1, -0.01),
        (2, -0.02),
        (3, -1),
        (4, -0.2),
        (5, 5.1),
        (6, 2.1),
    ]:
        bad = good.copy()
        bad[index] = value
        assert not model.summarize([good, bad])["passes"]


def test_bounded_search_matches_exhaustive(model, monkeypatch):
    base = np.array([[15, 1, 1], [15, 1, 1], [15, 1, 0]])
    bank = SimpleNamespace(hz=np.array([10, 30, 50]))

    def scenarios(bank, n):
        g = np.broadcast_to(np.eye(3), (2, 3, 3, 3)).copy()
        g[1, :, 0, 1] = 0.1
        return g, np.ones((2, 3, 3, 3)), np.zeros((2, 3, 3))

    monkeypatch.setattr(model, "scenarios", scenarios)
    exp = model.Experiment(bank, base, base)
    scores = []
    for p in product(range(14, 17), repeat=3):
        target = base.copy()
        target[:, 0] = p
        row = model.summarize([exp.evaluate(target)])
        if row["passes"]:
            scores.append(row["worst"])
    best, counts = model.search([exp], base)
    assert best is not None
    assert counts["space"] == 27
    assert model.summarize([exp.evaluate(best)])["worst"] == pytest.approx(max(scores))
    with pytest.raises(ValueError):
        model.search([exp], base + 1)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_corpus(model):
    from study_multiband import FILES, study
    from study_physical import read

    results = study()
    searches, reports, grid = results
    assert len(searches) == 24
    for row in searches:
        if row["mode"] == "multiflight":
            assert len(set(row["sources"].split() + [row["held_out"]])) == 3
        assert row["refined"] <= row["evaluated"] <= row["space"]
    for r in reports:
        if r["role"] == "train":
            assert r["passes"]
        elif r["mode"] == "multiflight":
            assert r["flight"] not in r["sources"].split()
    for a, b in zip(grid, read("lpv_grid"), strict=True):
        assert a["flight"] == b["flight"]
        assert a["candidate"].split()[:6] == b["candidate"].split()
        for field in ("worst", "effort", "peak", "yaw"):
            assert a[field] == pytest.approx(float(b[field]), abs=1e-7)
    for name, rows in zip(FILES, results, strict=True):
        for saved, row in zip(read(name), rows, strict=True):
            for k, v in row.items():
                if isinstance(v, str):
                    assert saved[k] == v
                else:
                    assert v == pytest.approx(float(saved[k]), abs=1e-7)
