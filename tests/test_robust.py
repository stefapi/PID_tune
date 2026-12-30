import csv
import os
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def bench(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import robust

    return robust


def test_integer_grid_and_tiny_gains(bench):
    pid = np.array([40, 85, 3])
    grid = bench.grid(pid)
    np.testing.assert_array_equal(grid[0], np.ones(3))
    assert len(grid) == 9 and np.all(grid[:, 2] == 1)
    np.testing.assert_allclose(grid * pid, np.rint(grid * pid))
    assert len(bench.grid([1, 1, 1])) == 1
    with pytest.raises(ValueError):
        bench.grid([20, 10, 0])


def test_minimax_rejects_bad_scenario_and_can_abstain(bench):
    tracking = np.array([[10.0, 7, 8], [10, 11, 9]])
    scores = bench.Scores(
        tracking,
        np.zeros_like(tracking),
        np.ones_like(tracking),
        np.full_like(tracking, 0.95),
    )
    assert scores.choose(nominal=True) == 1
    assert scores.choose() == 2
    for field, value in (
        ("clip", 0.01),
        ("effort", 1.03),
        ("radius", 0.96),
        ("radius", 1.01),
    ):
        arr = getattr(scores, field)
        old = arr[1, 2]
        arr[1, 2] = value
        assert scores.choose() == 0
        arr[1, 2] = old
    tracking[1] = 0
    assert scores.choose() == 0


def test_disturbance_and_clean_replay(bench):
    from propulsion import Model
    from study_propulsion import evaluate

    rms = np.array([30.0, 100.0])
    clean, positive, negative = np.split(bench.forcing(512, 1000, rms, 7), 3)
    draws = bench.forcing(512, 1000, rms, (7, 17))
    assert draws.shape == (10, 512)
    np.testing.assert_array_equal(draws[:6], np.vstack([clean, positive, negative]))
    assert not np.array_equal(draws[6:8], positive)
    assert not clean.any()
    np.testing.assert_array_equal(negative, -positive)
    np.testing.assert_allclose(np.sqrt((positive**2).mean(1)), rms)
    hz = np.fft.rfftfreq(512, 0.001)
    assert np.max(abs(np.fft.rfft(positive)[:, (hz < 5) | (hz > 45)])) < 1e-8
    model = Model(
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
    b = np.zeros((14, 2, 512))
    b[6:10] = 50
    b[0] = 10 * np.cos(0.07 * np.arange(512))
    scales = bench.grid([40, 50, 3])
    scores = bench.assess([model], b, scales, rms, 7)
    _, tracking, clip, d, _ = evaluate(model, b, scales)
    for x, y in [(scores.tracking, tracking), (scores.clip, clip), (scores.effort, d)]:
        np.testing.assert_allclose(x[0], y)
    assert not np.allclose(scores.tracking[0], scores.tracking[1])
    with pytest.raises(ValueError, match="invalid uncertainty"):
        bench.assess([model], b, scales, np.array([1.0, np.nan]), 7)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_robustness(bench):
    from study_robust import study

    rows = list(study())
    local = [r for r in rows if r["source"] == r["target"]]
    assert len(local) == 20
    assert sum(r["status"] == "evaluated" for r in local) == 16
    assert sum(r["status"] == "transfer" for r in rows) == 8
    with (ROOT / "data/reference/airframe.csv").open() as f:
        baseline = {
            (r["source"], r["target"], r["axis"]): float(r["delta_error_pct"])
            for r in csv.DictReader(f)
            if r["source"] != r["target"]
            and r["variant"] == {"roll": "v3", "pitch": "individual"}.get(r["axis"])
        }
    changes = [r for r in rows if r["status"] == "changed profile"]
    assert len(changes) == 8
    for r in changes:
        assert r["v4_delta"] == baseline[r["source"], r["target"], r["axis"]]
    for r in local:
        if r.get("robust_change"):
            assert r["robust_validation"] >= 0.1
            if r["robust_pass"]:
                assert r["robust_clip_pp"] <= 0 and r["robust_d_pct"] <= 2.00001
                assert r["robust_test"] >= 0.1
