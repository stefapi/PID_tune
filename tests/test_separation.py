import csv
import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import separation

    return separation


def test_prefix_ignores_later_windows(model):
    x = np.ones((20, 4))
    y = 1.5 * x
    y[12:] *= -5
    cal = model.automatic(np.arange(20) // 2, y, x)
    assert cal.accepted and cal.groups == 6 and cal.gain == 1.5


def test_no_calibration_if_single_group_dominates(model):
    x = np.ones((15, 5))
    x[0] *= 100
    cal = model.automatic(np.arange(len(x)), 2 * x, x)
    assert not cal.accepted and cal.gain == 1


def test_feedback_scaling(model):
    k = np.array([[1, 2], [3, 4], [5j, 6j]])
    np.testing.assert_allclose(model.feedback_ratio(k, [0.5, 0.5, 0.5]), [2, 2])
    np.testing.assert_allclose(
        model.feedback_ratio(k, [1, 1, 2]), k.sum(0) / (k.sum(0) + k[2])
    )
    with pytest.raises(ValueError):
        model.feedback_ratio(k, [0, 0, 0])


def test_recover_known_plant(model):
    hz = np.arange(5, 61, 2)
    s = 2j * np.pi * hz
    g = 100 * np.exp(-0.003 * s) / (s * (1 + 0.009 * s))
    ctrl = np.array([0.4 + 0 * s, 4 / s, 0.0005 * s])
    fft = np.zeros((6, 12, len(hz)), complex)
    fft[0] = 1
    fft[5] = 0.05j
    fft[1] = g * ((ctrl[0] + ctrl[1]) * fft[0] + fft[5]) / (1 + g * ctrl.sum(0))
    np.testing.assert_allclose(model.closed_fit(hz, fft, ctrl), g)
    with pytest.raises(ValueError):
        model.closed_fit(hz, fft * 0, ctrl)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_study(model, tmp_path, monkeypatch):
    import study_separation as bench

    root = Path(__file__).resolve().parents[1] / "data/reference"
    bench.write(tmp_path)
    for name, count in (("gain", 38), ("separation", 336), ("injection", 90)):
        with (root / f"{name}.csv").open(newline="") as stream:
            expected = list(csv.DictReader(stream))
        with (tmp_path / f"{name}.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == count
        for r, ref in zip(rows, expected, strict=True):
            for key, v in ref.items():
                if r[key] != v:
                    assert float(r[key]) == pytest.approx(float(v), abs=1.1e-6)
    monkeypatch.setattr(bench, "references", lambda _: pytest.fail("CHIRP access"))
    free = tmp_path / "free"
    free.mkdir()
    bench.write(free, free_only=True)
    for name in ("gain.csv", "separation.csv"):
        assert (free / name).read_bytes() == (tmp_path / name).read_bytes()
    assert not (free / "injection.csv").exists()
