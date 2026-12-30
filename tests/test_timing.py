import csv
import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import timing

    return timing


@pytest.mark.parametrize(
    "kind,lag,slow,fast",
    [("body", -1.75, 0, 0), ("motor", 3.25, 28, 3), ("direct", 4.5, 17, 0)],
)
def test_fractional_delay_and_poles(model, kind, lag, slow, fast):
    hz = np.arange(5, 46, dtype=float)
    x = np.ones((4, len(hz)), complex)
    q = np.exp(-2j * np.pi * hz / 2000)
    y = x * 2 * np.exp(-2j * np.pi * hz * lag / 1000)
    for tau in (slow, fast):
        if tau:
            a = np.exp(-0.5 / tau)
            y *= (1 - a) / (1 - a * q)
    fit = model.fit_path(x, y, hz, 2000, kind)
    assert (fit.delay, fit.slow, fit.fast) == (lag, slow, fast)
    assert fit.low <= lag <= fit.high
    np.testing.assert_allclose(x * fit.response(hz, 2000), y)


def test_no_excitation(model):
    with pytest.raises(ValueError):
        model.fit_path(np.zeros((3, 5)), np.ones((3, 5)), np.arange(5), 2000, "motor")


def test_joint_filter(model):
    rng = np.random.default_rng(42)
    x = rng.normal(size=(2, 40, 5)) + 1j * rng.normal(size=(2, 40, 5))
    y = (1 + 2j) * x[0] - 0.5j * x[1]
    h = model.wiener(x, y, penalty=0)
    np.testing.assert_allclose(np.einsum("iwf,fi->wf", x, h), y)


def test_calibration_excludes_late_gyro(model):
    from study_timing import calibrate

    groups = np.array([1, 1, 3, 7, 10, 12, 16])
    x = np.ones((7, 5))
    y = 2 * x
    y[3:] = 100
    gain, late = calibrate(groups, y, x)
    assert gain == 2
    np.testing.assert_array_equal(late, groups >= 7)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_reproduction(model):
    from study_timing import study

    root = Path(__file__).resolve().parents[1] / "data/reference"
    delays, rows, calibration = study()
    assert (len(delays), len(rows), len(calibration)) == (300, 532, 144)
    for r in rows:
        assert r["windows"] > 2
        assert (r["split"] == "flight") == (r["source"] != r["target"])
        assert r["oracle_explained_pct"] >= r["explained_pct"] - 1e-8
    for name, data in zip(
        ("delays", "timing", "calibration"), (delays, rows, calibration), strict=True
    ):
        with (root / f"{name}.csv").open(newline="") as stream:
            for expected, actual in zip(csv.DictReader(stream), data, strict=True):
                for key, value in actual.items():
                    if isinstance(value, str):
                        assert value == expected[key]
                    else:
                        assert value == pytest.approx(
                            float(expected[key]), abs=0.00000051
                        )


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_unseen_gyro_not_used_as_input(model):
    from study_multiflight import compatible, load

    flights, sessions = load()
    src = flights[0]
    dst = next(f for f in flights if compatible(src.profile, f.profile))
    fit = model.train(src, sessions[src.profile.name])
    b = dst.blocks[:, :10].copy()
    y, p = fit.predict(b)
    b[1] *= -1
    other, q = fit.predict(b)
    np.testing.assert_allclose(other["acceleration"], -y["acceleration"])
    for key in p:
        np.testing.assert_array_equal(p[key], q[key])
