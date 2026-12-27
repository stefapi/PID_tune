import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import physical

    return physical


def test_identify_voltage_and_delay(model):
    rng = np.random.default_rng(42)
    b = np.zeros((37, 8, 601))
    b[36] = rng.uniform(0.8, 1.2, (8, 1))
    v = model.voltage(b, 1)
    b[6:10] = rng.uniform(5, 70, (4, 8, 601))
    b[10:14, :, 0] = 500
    pole = np.exp(-1 / 30)
    for k in range(600):
        t = max(0, k - 2)
        u = b[6:10, :, t]
        b[10:14, :, k + 1] = pole * b[10:14, :, k] + (1 - pole) * (
            100 + 20 * v[:, t] * u / (1 + 0.01 * u)
        )
    drive = model.Drive.fit(b, v, 1000, True)
    np.testing.assert_array_equal(drive.delay, 2)
    np.testing.assert_allclose(drive.pole, pole)
    np.testing.assert_allclose(drive.curvature, 0.01)
    np.testing.assert_array_equal(drive.exponent, 1)
    starts = np.arange(4, 570, 20)
    np.testing.assert_allclose(
        drive.predict(b, v, starts, 20), b[10:14, :, starts + 20].reshape(4, -1) / 1000
    )
    with pytest.raises(ValueError):
        model.voltage(b[:36], 1)
    assert (model.voltage(b[:36], None) == 1).all()


def test_causal_delays(model):
    signs = np.array([[1, -1, 1, -1], [1, 1, -1, -1], [1, -1, -1, 1]])
    z = np.zeros(4)
    drive = model.Drive(z, z + 1, z, z, z, np.array([2, 0, 0, 0]))
    body = model.Physical(
        signs,
        drive,
        None,
        np.array([[1, 1, 1], [0, 0, 0]]),
        np.array([1, 2, 3]),
        np.full(3, 2),
        np.zeros(3),
    )
    plant = body.plant(np.ones((36, 1, 10)), 1, 1000)
    old = np.zeros((4, 1))
    new = old.copy()
    new[0] = 1
    response = np.stack(
        [plant.step(k, new if k == 0 else old, old)[:, 0] for k in range(9)]
    )
    np.testing.assert_array_equal(np.argmax(response, axis=0), [3, 4, 5])
    assert np.count_nonzero(response) == 3


def test_uncertain_model_can_veto(model):
    from study_quad import choose

    ids = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)]
    a = np.zeros((4, 6))
    a[:, 3] = [0, 0.8, 0.5, 0]
    b = a.copy()
    b[1, 0] = -3
    assert choose(ids, [a])[0] == 1
    assert choose(ids, [a, b])[0] == 2
    b[2, 3] = 0.05
    assert choose(ids, [a, b])[0] == 0


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_physical_corpus(model):
    from study_physical import read, study

    decisions, drives, angular = study()
    assert (len(decisions), len(drives), len(angular)) == (30, 84, 21)
    for row in decisions:
        if row["mode"] == "transfer":
            assert row["flight"] not in row["sources"].split() and row["models"] == 8
        if row["method"] == "robust" and row["passed"] != "":
            assert row["selection_min"] >= 0.1
    for name, rows in zip(
        ("physical", "drive", "torque"), (decisions, drives, angular), strict=True
    ):
        for saved, row in zip(read(name), rows, strict=True):
            for key, value in row.items():
                if isinstance(value, (float, np.floating)):
                    assert value == pytest.approx(float(saved[key]), abs=1e-6)
                else:
                    assert str(value) == saved[key]
