import csv
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def bench(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import hybrid

    return hybrid


def test_joint_search_rejects_disagreement_and_unstable_models(bench):
    from robust import Scores

    tracking = np.array([[10.0, 7.0, 8.0], [10.0, 8.0, 9.0]])
    scores = Scores(
        tracking,
        np.zeros_like(tracking),
        np.ones_like(tracking),
        np.full_like(tracking, 0.95),
    )

    def criterion(v):
        return bench.Forecast(np.full(5, v, dtype=float), 0, np.zeros((5, 3)))

    band = [criterion(v) for v in (0, 1, 3)]
    acro = [criterion(v) for v in (0, 3, 3)]
    assert scores.choose() == 1
    assert bench.choose(scores, band, acro) == 2
    acro[2].gains[4] = -0.1
    assert bench.choose(scores, band, acro) == 1
    scores.radius[1, 1] = 1.0
    assert bench.choose(scores, band, acro) == 0
    scores.radius[1, 1] = 0.95
    band[1].gains[2] = np.nan
    assert bench.choose(scores, band, acro) == 0


def test_acro_gain_matches_feedback_with_feedforward(bench):
    from differential import Loop

    s = 2j * np.pi * np.arange(6, 61, 2)
    g = 150 * np.exp(-0.002 * s) / (s * (1 + 0.007 * s))
    p, i, d = np.ones_like(s), 10 / s, 0.005 * s / (1 + 0.002 * s)
    r = np.ones((3, len(s)))
    f = 0.004 * s * r
    loop = Loop(p, i, d, g / (1 + g * (p + i + d)), np.ones_like(s))

    def err(a, b, c):
        controller = a * p + b * i
        return np.linalg.norm(
            r - g * (controller * r + f) / (1 + g * (controller + c * d))
        )

    scale = [1.05, 0.95, 1.03]
    expected = 100 * (1 - err(*scale) / err(1, 1, 1))
    assert bench.acro_gain(loop, scale, r, f) == pytest.approx(expected)
    h = loop.injection.copy()
    h[0] = np.nan
    anchored = bench.anchored([loop], h)[0]
    np.testing.assert_allclose(anchored.injection, h[1:])


def test_no_validation_or_test_in_spectral_identification(bench):
    b = np.random.default_rng(42).normal(size=(6, 25, 512))
    record = SimpleNamespace(
        blocks=b,
        groups=np.arange(25),
        fit=SimpleNamespace(baseline=SimpleNamespace(model=SimpleNamespace(rate=1000))),
    )
    _, first = bench.training_loops(record)
    b[:, record.groups % 5 >= 3] = np.nan
    _, second = bench.training_loops(record)
    for a, c in zip(first, second, strict=True):
        np.testing.assert_array_equal(a.injection, c.injection)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_hybrid(bench):
    from study_hybrid import study

    def key(r):
        return r["source"], r["target"], r["axis"], r["status"]

    with (ROOT / "data/reference/robust.csv").open() as f:
        baseline = {key(r): r for r in csv.DictReader(f)}
    rows = list(study())
    assert len(rows) == len(baseline) == 40
    assert {key(r) for r in rows} == baseline.keys()
    for r in rows:
        old = baseline[key(r)]
        if r["status"] in ("transfer", "evaluated"):
            assert r["v7_change"] == int(old["robust_change"])
            if r["v7_change"]:
                assert r["v7_test"] == pytest.approx(
                    float(old["robust_test"]), abs=1e-6
                )
            if r["v9_change"] and r["status"] == "evaluated":
                assert r["v9_votes"] == 5
                assert (
                    min(r["v9_spectral_min"], r["v9_frequency_min"], r["v9_validation"])
                    >= 0.1
                )
                assert np.isfinite(r["v9_anchored_min"])
        if r["status"] == "changed profile":
            assert r["ensemble_delta"] == float(old["ensemble_delta"])
            assert r["v9_valid"] >= 4
            assert np.isfinite(r["v9_delta"])
