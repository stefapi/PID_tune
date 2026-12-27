import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import loop_margins

    return loop_margins


def test_crossings_and_missing_support(model):
    hz = np.array([10, 20, 30])
    loop = np.array([2, 0.5, 0.125]) * np.exp(1j * np.deg2rad([-90, -150, -210]))
    gain, phase, delay = model.crossings(hz, loop)
    assert gain == pytest.approx(20 * np.log10(4))
    assert phase == pytest.approx(60)
    assert delay == pytest.approx(1000 / 90)
    assert model.crossings(hz, loop * 0.1j) == (None, None, None)
    assert model.crossings(hz, loop * np.exp(-1j * np.deg2rad(80)))[1] == pytest.approx(
        -20
    )


def test_refine_between_samples(model):
    def objective(case, x):
        return np.stack((2 - (x - 3.38) ** 2, case - (x - 0.1) ** 2), axis=-1)

    grid = objective(np.arange(2)[:, None], np.broadcast_to(np.arange(21), (2, 21)))
    best = model.refine(grid, objective)
    assert np.all(best > grid.max((0, 1)))
    np.testing.assert_allclose(best, [2, 1], atol=1e-4)


def test_uncertainty_never_promotes_a_failure(model):
    baseline = np.array([1.0, 1, 1, 1, 0, 1, 1])
    radius = np.full(7, 0.05)
    assert model.classify(baseline, radius) == "supported"
    baseline[3] = -0.01
    assert model.classify(baseline, radius) == "uncertain"
    baseline[6] = 2.17
    assert model.classify(baseline, radius) == "rejected"


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_corpus(model):
    from study_loop_margins import FILES, KEYS, study
    from study_physical import read

    results = study()
    margins, search, report = results
    assert len(search) == 12
    assert sum(r["role"] == "original" for r in margins) == 21
    for row in margins:
        for field in ("gain_db", "phase_deg", "delay_ms"):
            assert (row[field] == "") == (row[field + "_points"] == 0)
    for row in search:
        if row["mode"] == "multiflight":
            assert row["test"] not in row["sources"].split()
    for r in report:
        for j, k in enumerate(KEYS):
            assert (r[k] - r["fixed_" + k]) * (1 if j < 5 else -1) <= 1e-7
        if r["decision"] == "supported":
            assert r["passes"]
    for name, rows in zip(FILES, results, strict=True):
        for saved, row in zip(read(name), rows, strict=True):
            for k, v in row.items():
                if isinstance(v, str):
                    assert saved[k] == v
                else:
                    assert v == pytest.approx(float(saved[k]), abs=1e-7)
