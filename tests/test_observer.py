import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import observer

    return observer


@pytest.mark.parametrize("lead", [0, 0.012])
def test_identification_known_plant(model, lead):
    rate = 2000.0
    pole = np.exp(-1 / (0.016 * rate))
    rng = np.random.default_rng(42)
    u = rng.normal(size=(3, 60, 2048))
    gyro = np.zeros_like(u)
    state = np.zeros_like(u[:, :, 0])
    for t in range(6, u.shape[-1]):
        new = pole * state + (1 - pole) * 900 * u[:, :, t - 6]
        gyro[:, :, t] = gyro[:, :, t - 1] + new / rate + lead * (new - state)
        state = new
    hz, h, coh, p = model.spectrum(u, gyro, rate)
    a, d, g, l, _ = model.fit_axis(hz, h[0], coh[0], p[0], rate, bool(lead))
    assert d == 5
    assert a == pytest.approx(pole, abs=0.005)
    assert g == pytest.approx(900, rel=0.08)
    assert l == pytest.approx(lead, abs=0.0008)
    with pytest.raises(ValueError):
        model.spectrum(u * 0, gyro, rate)


def test_kalman_noise_and_rejection(model):
    a = np.tile(np.diag([1, 0.8, 0.9]), (3, 1, 1))
    a[:, 0, 1:] = 0.001
    q = np.tile(np.diag([0.01, 100, 100]), (3, 1, 1))
    k = model.kalman(a, q, np.array([0.1, 1.0, 10.0]))
    assert 1 > k[0, 0] > k[1, 0] > k[2, 0] > 0
    assert np.all(k[:, 1:] > 0)
    with pytest.raises(ValueError):
        model.fit_axis(
            np.arange(5, 80), np.ones(75), np.zeros(75), np.ones(75), 2000, True
        )


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_causal_observer_and_variants(model):
    from study_quad import load

    f = next(load(battery=True))
    m, _ = model.Hybrid.fit(f)
    b = f.b[:, :2].copy()
    k = np.array([220, 300])
    run = m.forecast(f, b, k)
    b[:, :, 301:] *= 0.5
    b[21:24, :, 301:] += 20
    altered = m.forecast(f, b, k)
    for attr in ("spectral", "state", "nominal", "hybrid"):
        np.testing.assert_allclose(
            getattr(run, attr), getattr(altered, attr), atol=1e-10, rtol=0
        )
    baseline, corrected = run.variant(f.pid)
    np.testing.assert_allclose(baseline, run.nominal)
    np.testing.assert_allclose(corrected, run.hybrid)
    pid = f.pid.copy()
    pid[0, 0] += 1
    physical, hybrid = run.variant(pid)
    np.testing.assert_allclose(hybrid - corrected, physical - baseline, atol=1e-10)
    assert np.max(abs(physical - baseline)) > 1e-7


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_observer_corpus(model):
    from study_observer import read, study

    results = study()
    gates, errors, response, sensitivity = results
    assert (len(gates), len(errors), len(sensitivity)) == (10, 240, 248)
    assert len({(r["flight"], r["axis"]) for r in response}) == 21
    assert all(r["max_difference"] < 1e-10 for r in sensitivity)
    for row in gates:
        if row["mode"] == "transfer":
            assert row["flight"] not in row["sources"].split()
    for name, rows in zip(
        ("observer_gate", "observer", "motor_response", "pid_sensitivity"),
        results,
        strict=True,
    ):
        for saved, row in zip(read(name), rows, strict=True):
            for key, value in row.items():
                if isinstance(value, (float, np.floating)):
                    assert value == pytest.approx(float(saved[key]), abs=1e-7)
                else:
                    assert str(value) == saved[key]
