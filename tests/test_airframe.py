"""Known torques, closed-loop equivalence and held-out Blackbox comparisons."""

import os
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def bench(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import study_airframe

    return study_airframe


@pytest.fixture
def model(bench):
    from propulsion import Model

    return Model(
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


def synthetic(model, asymmetric=False, reaction=0.0, drag=0.0):
    n = 4096
    blocks = np.zeros((14, 10, n))
    rng = np.random.default_rng(42)
    # Independent rotor tones with changing collective across windows.
    freq = rng.integers(30, 170, (4, 10, 1))
    rpm = np.linspace(0.5, 1.3, 10)[:, None] + 0.07 * np.sin(
        2 * np.pi * freq * np.arange(n) / n
    )
    blocks[10:] = rpm * 1000
    signs = np.array(model.signs)[:, None, None]
    weights = signs * model.acceleration / 4
    if asymmetric:
        weights *= np.array([0.88, 1.08, 1.12, 0.92])[:, None, None]
    torque = (weights * rpm**2).sum(0)
    torque -= torque.mean(1, keepdims=True)
    spin = (rpm * signs).mean(0)
    torque += reaction * model.rate * (spin - np.roll(spin, 1, axis=1))
    for k in range(n):
        blocks[1, :, k] = (
            blocks[1, :, k - 1] + torque[:, k - model.delay] / model.rate
        ) / (1 + drag / model.rate)
    return blocks


def test_recover_damping_and_delay(bench, model):
    b = synthetic(model, drag=40)
    body = bench.estimate(model, b[:, :7], "roll")
    assert body.model.delay == model.delay
    assert body.model.damping == 40
    assert body.model.acceleration == pytest.approx(model.acceleration, rel=0.01)
    test = bench.spectrum(b[:, 7:], model.rate)
    assert body.loss(test) < 0.001
    # The observed gyro is never an input to the predicted acceleration.
    b[1] *= 100
    np.testing.assert_equal(
        body.predict(test), body.predict(bench.spectrum(b[:, 7:], model.rate))
    )


def test_rotor_asymmetry_and_reaction(bench, model):
    b = synthetic(model, asymmetric=True)
    symmetric = bench.estimate(model, b, "pitch")
    body = bench.estimate(model, b, "pitch", asymmetric=True)
    assert body.loss(bench.spectrum(b, model.rate)) < 0.1 * symmetric.loss(
        bench.spectrum(b, model.rate)
    )
    b = synthetic(model, reaction=500)
    yaw = bench.estimate(model, b, "yaw", damping=False)
    assert yaw.reaction == pytest.approx(500, rel=0.06)
    assert yaw.model.delay == model.delay
    assert yaw.model.damping == 0
    b[10, 0, 0] = 0
    with pytest.raises(ValueError, match="eRPM"):
        bench.estimate(model, b, "yaw")


def test_damped_temporal_loop(bench, model):
    from propulsion import replay

    model = replace(model, damping=20)
    n = 256
    b = np.zeros((14, 1, n * 24))
    b[6:10] = 50
    b[0] = np.sin(2 * np.pi * 3 * np.arange(n * 24) / n)
    y, clip, _ = replay(model, b, [(1, 1, 1)])
    assert not clip.any() and model.radius() < 1
    measured = np.fft.rfft(y[0, 0, -n:])[3] / np.fft.rfft(b[0, 0, -n:])[3]
    np.testing.assert_allclose(
        measured, model.transfer(np.array([3 * model.rate / n]))[1], rtol=1e-8
    )


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_airframe_corpus(bench, monkeypatch):
    rows = [r for r in bench.study() if r["source"] == r["target"]]
    baseline = [r for r in rows if r["variant"] == "v3"]
    assert len(baseline) == 20 and len({r["source"] for r in baseline}) == 7
    assert sum(r["test"] for r in baseline) == 160
    assert sum(r["selected"] for r in rows) == 20
    assert all(r["folds"] == 5 and np.isfinite(r["cv_error"]) for r in rows)
    # Transfer must work without any call to the sweep analyzer.
    monkeypatch.setattr(
        bench.chirp, "analyze_session", lambda *_: pytest.fail("CHIRP leaked")
    )
    transfers = list(bench.study(transfer=True))
    assert all(r["source"] != r["target"] for r in transfers)
    assert len([r for r in transfers if r["variant"] == "reaction"]) == 8
