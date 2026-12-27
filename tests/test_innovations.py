import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import temporal_notches

    return temporal_notches


def test_time_notch_matches_frequency_response(model):
    from vibration import notch

    hz = np.array([180, 240, 450])
    t = np.arange(4096) / 4000
    signal = np.cos(2 * np.pi * hz[:, None] * t)
    y = model.biquad(signal, np.full_like(signal, 240), np.ones_like(signal), 5, 4000)
    expected = (
        np.exp(2j * np.pi * hz[:, None] * t) * notch(hz, 240, 5, 4000)[:, None]
    ).real
    np.testing.assert_allclose(y[:, 1000:], expected[:, 1000:], atol=1e-10)
    np.testing.assert_allclose(
        model.biquad(signal, np.full_like(signal, 240), np.zeros_like(signal), 5, 4000),
        signal,
    )


def test_tracker_is_causal(model):
    h = {"dyn_notch_min_hz": "100", "dyn_notch_max_hz": "600", "dyn_notch_count": "2"}
    x = np.random.default_rng(42).normal(size=(3, 2, 1024))
    a, b = model.tracks(x, h, 4000)
    x[..., 512:] *= 30
    c, d = model.tracks(x, h, 4000)
    np.testing.assert_array_equal(a[..., :513], c[..., :513])
    np.testing.assert_array_equal(b[..., :513], d[..., :513])
    assert not b[..., :256].any()


def test_regression_uses_training_targets_only(model):
    from innovations import predict

    x = np.random.default_rng(42).normal(size=(3, 10, 64))
    train = np.arange(10) < 6
    y = x[:1] * 1.5 + 3
    pred = predict(x, y, train)
    assert np.linalg.norm(pred - y) / np.linalg.norm(y) < 0.01
    y[:, ~train] = 1e6
    np.testing.assert_allclose(pred, predict(x, y, train))


def test_paired_risk(model):
    from pid_risk import events, resample, select

    indices = resample(np.repeat(np.arange(5), 3), np.random.default_rng(0))
    assert np.all(np.diff(indices.reshape(-1, 3), axis=1) == 1)
    scores = np.array([[0.5, -1, 1, 1], [0.8, 1, 0, 1], [-1, 0, 3, 0]])
    outcomes = events(scores)
    assert outcomes[:, 4].tolist() == [True, False, False]
    best, passed = select(outcomes.astype(float), scores)
    assert best == 0 and passed
    assert not select(outcomes[1:].astype(float), scores[1:])[1]


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
@pytest.mark.parametrize("module", ["study_innovations", "study_pid_risk"])
def test_corpus(model, module):
    import importlib

    from study_physical import read

    bench = importlib.import_module(module)
    results = bench.study()
    if module == "study_innovations":
        assert list(map(len, results)) == [126, 42]
        for row, ref in zip(results[1], read("vibration_notches"), strict=True):
            for k in ("combined", "rpm"):
                assert row[k + "34"] == pytest.approx(float(ref[k]), abs=1e-7)
    else:
        assert list(map(len, results)) == [111, 35]
        assert sum(r["selected"] for r in results[0]) == 7
        assert all(r["p_joint"] <= r["p_improve"] for r in results[0])
    for name, rows in zip(bench.FILES, results, strict=True):
        for saved, row in zip(read(name), rows, strict=True):
            for k, v in row.items():
                if isinstance(v, str):
                    assert saved[k] == v
                else:
                    assert v == pytest.approx(float(saved[k]), abs=1e-7)
