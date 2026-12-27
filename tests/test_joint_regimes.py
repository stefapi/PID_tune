import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import regimes

    return regimes


def test_source_partition(model):
    train = np.arange(90).reshape(30, 3)
    labels, test = model.partition(train, np.array([[-50, 0, 1], [1000, 0, 0]]))
    np.testing.assert_array_equal(np.bincount(labels), [10, 10, 10])
    np.testing.assert_array_equal(test, [0, 2])


def test_limiter(model):
    signals = np.zeros((3, 3, 4))
    signals[0, 1] = 600
    signals[:, 2] = 400
    signs = np.array([[1, 1, -1, -1], [1, -1, 1, -1], [1, -1, -1, 1]])
    result = model.authority(signals, 500, signs)
    np.testing.assert_allclose(result[:, 0], 1)
    assert result[0, 1] == 0
    np.testing.assert_allclose(result[:, 2], 100 / 160)


def test_tpa_and_dmax(model, monkeypatch):
    b = np.zeros((36, 2, 20))
    b[20, 1] = 100
    h = {
        "d_max": "60,0,0",
        "tpa_mode": "0",
        "tpa_low_always": "0",
        "tpa_rate": "50",
        "tpa_breakpoint": "1400",
        "anti_gravity_cutoff_hz": "5",
        "anti_gravity_gain": "0",
        "anti_gravity_p_gain": "0",
    }
    f = SimpleNamespace(
        rate=2000,
        pid=np.full((3, 3), 30),
        h=h,
        ctrl=SimpleNamespace(limits=(500, 500, 400)),
    )
    monkeypatch.setattr(model, "filtered_acceleration", lambda *args: 0)
    monkeypatch.setattr(model, "d_boost", lambda *args: np.ones((3, 2, 20)))
    gains, _ = model.gains(f, b, np.ones((3, 4)), f.pid)
    np.testing.assert_allclose(gains[0, 0], [1, 0.5])
    np.testing.assert_allclose(gains[1, 0], [1, 1])
    np.testing.assert_allclose(gains[2, 0], [2, 1])
    np.testing.assert_allclose(gains[2, 1], [1, 0.5])


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_corpus(model):
    from study_physical import read
    from study_regimes import FILES, study

    results = study()
    assert list(map(len, results)) == [84, 63, 72, 18]
    local, support, changes, spread = results
    assert all(r["windows"] >= 12 and not r["fallback"] for r in support)
    for result, reference, fields in [
        (local, "joint_local", ["gyro", "motor"]),
        (changes, "joint_changes", ["delta_error"]),
    ]:
        actual = [r for r in result if r["method"] == "joint"]
        expected = [r for r in read(reference) if r["method"] == "joint"]
        for a, b in zip(actual, expected, strict=True):
            for field in fields:
                assert a[field] == pytest.approx(float(b[field]), abs=1e-7)
    for row in spread:
        assert len({row[k] for k in ("source", "target", "witness")}) == 3
        assert row["structural"] == max(row["between"], row["model_gap"])
        if row["direction_resolved"]:
            assert row["witness_changed"] and row["changed"]
            assert row["adjusted_low"] * row["adjusted_high"] > 0
    for name, rows in zip(FILES, results, strict=True):
        for saved, row in zip(read(name), rows, strict=True):
            for k, v in row.items():
                if isinstance(v, str):
                    assert saved[k] == v
                else:
                    assert v == pytest.approx(float(saved[k]), abs=1e-7)
