import csv
import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import temporal

    return temporal


def test_band_trace(model):
    t = np.arange(1000) / 1000
    signal = np.sin(2 * np.pi * 20 * t)
    spectrum = np.fft.rfft((signal + np.sin(2 * np.pi * 100 * t)) * np.hanning(1000))
    np.testing.assert_allclose(
        model.temporal(spectrum[5:46], 1000, 1000), signal[250:750], atol=0.0001
    )


def test_motor_recovery_and_battery(model):
    b = np.ones((21, 1, 400))
    b[10:14] = 1000
    b[10] = 1200
    b[10:14, :, 100:200] *= 0.4
    b[20] = 1500
    args = (1000, [1, -1, 1, -1], 1500)
    x, w = model.design(b, *args)
    assert w[:, :200].max() == 0 and w[:, 200:].max() > 0
    assert not x[2:4].any()
    b[20, :, 200:] = 1400
    changed, _ = model.design(b, *args)
    assert changed[2:4].any()
    np.testing.assert_array_equal(x[:, :, :200], changed[:, :, :200])
    b[20] = 0
    with pytest.raises(ValueError):
        model.design(b, *args)


def test_drag_and_inactive_terms(model):
    x = np.zeros((6, 1, 10))
    x[4] = np.arange(10)
    assert not model.ridge(x, -x[4]).any()
    assert model.ridge(x, x[4])[4] > 0


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_heldout_gyro_is_only_a_target(model):
    from study_multiflight import compatible, load

    flights, sessions = load(channels=("vbatLatest",))
    src = flights[0]
    target = next(f for f in flights if compatible(src.profile, f.profile))
    fit = model.train(src, sessions[src.profile.name])
    b = target.blocks[:, :10].copy()
    y, p, _, _ = fit.predict(b)
    b[1] *= -1
    other, q, _, _ = fit.predict(b)
    np.testing.assert_allclose(other, -y)
    for name in p:
        np.testing.assert_array_equal(p[name], q[name])


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_study(model):
    from study_temporal import study

    rows = list(study())
    assert len(rows) == 360
    assert len({r["source"] for r in rows}) == 6
    with (Path(__file__).resolve().parents[1] / "data/reference/temporal.csv").open(
        newline=""
    ) as stream:
        for expected, r in zip(csv.DictReader(stream), rows, strict=True):
            assert (r["split"] == "flight") == (r["source"] != r["target"])
            for k, v in r.items():
                if isinstance(v, str):
                    assert expected[k] == v
                else:
                    assert v == pytest.approx(float(expected[k]), abs=0.00000051)
