import importlib
import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture(autouse=True)
def scripts(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))


def test_recover_motor():
    from study_transfer36 import error, fit, response

    hz = np.arange(6, 601, 3)
    y = 6 * response(hz, 28, 2.125)
    energy = np.sum(abs(y) ** 2)
    band = hz, np.ones_like(hz) / energy, y.conj() / energy
    p = fit([band, band])
    assert p == pytest.approx((28, 2.125, 6))
    assert error(band, p) < 1e-5


def test_interpolation():
    from study_transfer36 import sinc2
    from temporal_notches import upsample

    y = np.cos(2 * np.pi * 600 * np.arange(2048) / 4000)
    x = y[::2]
    z = sinc2(x)
    np.testing.assert_array_equal(z[::2], x)
    assert np.max(abs(z - y)[16:-16]) < 0.001
    assert np.linalg.norm(z - y) < 0.2 * np.linalg.norm(upsample(x) - y)


def test_gesture_shift():
    from study_gestures import gestures, mixes, winner

    b = np.zeros((21, 16, 2))
    b[14, :4] = 100
    b[15, 4:8] = 90
    b[20, 8:12, 1] = 12
    labels, cuts = gestures(b)
    assert labels.tolist() == np.repeat(np.arange(4), 4).tolist()
    assert gestures(b[:, :4], cuts)[0].tolist() == [0] * 4
    for i, (_, ix) in enumerate(list(mixes(labels))[1:]):
        assert set(ix) == set(range(16))
        assert np.mean(labels[ix] == i) == 0.625
    assert len(list(mixes(labels[:6]))) == 2
    scores = np.array([[[2, 0, 1, 1], [1, 0, 1, 1]], [[3, 1, 1, 1], [1, 0, 1, 1]]])
    assert winner(scores[:1])[0] == 0
    best, passed = winner(scores)
    assert best == 1 and passed.tolist() == [False, True]


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
@pytest.mark.parametrize("module", ["study_transfer36", "study_gestures"])
def test_corpus(module):
    from study_physical import read

    bench = importlib.import_module(module)
    rows = bench.study()
    if module == "study_transfer36":
        assert list(map(len, rows)) == [23, 42]
        for r, old in zip(rows[1], read("temporal_notches"), strict=True):
            assert r["linear"] == pytest.approx(float(old["combined35"]), abs=1e-7)
    else:
        assert list(map(len, rows)) == [111, 42]
        assert sum(r["robust"] for r in rows[0]) == 7
        for r, old in zip(rows[0], read("risk_profiles"), strict=True):
            assert r["pid"] == old["pid"]
            assert r["test_gain"] == pytest.approx(float(old["test_gain"]), abs=1e-7)
    for name, table in zip(bench.FILES, rows, strict=True):
        for saved, row in zip(read(name), table, strict=True):
            for k, v in row.items():
                if isinstance(v, str):
                    assert saved[k] == v
                else:
                    assert v == pytest.approx(float(saved[k]), abs=1e-7)
