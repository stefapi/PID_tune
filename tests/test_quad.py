import csv
import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import quad

    return quad


def test_identification_and_window_boundaries(model):
    rng = np.random.default_rng(42)
    b = np.zeros((14, 6, 401))
    b[6:10] = rng.uniform(10, 80, (4, 6, 401))
    pole = np.exp(-1 / np.array([10, 22, 44, 58]))[:, None]
    b[10:14, :, 0] = rng.uniform(200, 1000, (4, 6))
    for k in range(400):
        b[10:14, :, k + 1] = pole * b[10:14, :, k] + (1 - pole) * (
            20 * b[6:10, :, k] + 100
        )
    m = model.fit_motors(b, 1000)
    np.testing.assert_allclose(m.pole, pole.ravel())
    u, x, y = model.chunks(b, 50)
    np.testing.assert_allclose(m.predict(u, x), y)
    with pytest.raises(ValueError):
        model.fit_motors(np.ones_like(b), 1000)


def test_control_terms(model):
    h = {
        "tpa_mode": 0,
        "tpa_breakpoint": 1400,
        "tpa_rate": 50,
        "tpa_low_always": 0,
        "anti_gravity_cutoff_hz": 5,
        "anti_gravity_gain": 140,
        "anti_gravity_p_gain": 100,
    }
    b = np.zeros((36, 1, 100))
    b[20, :, 20:] = 100
    p, ag, d = model.schedules(h, b, 2000)
    assert d[0, 0] == 1 and d[0, 20] == 0.5
    assert ag[0].max() == 0
    b[20, :, 40:] = 10
    p, ag, d = model.schedules(h, b, 2000)
    assert ag[0].max() > 0 and not ag[2].any()
    assert p[2, 0, 20] == 0.5 and p[0].max() > 1
    h.update(tpa_mode=1)
    assert model.schedules(h, b, 2000)[0][2, 0, 20] == 1
    state = model.DMax(
        {
            "d_max_gain": 37,
            "d_max_advance": 20,
            "Firmware revision": "db7df6e48",
            "ff_weight": "80,84,0",
        },
        2000,
    )
    for _ in range(200):
        boost = state.step(np.array([[0], [1e6], [0]]), np.array([[1e5], [0], [0]]))
    np.testing.assert_allclose(boost[:, 0], [1, 1, 0])


def test_shared_motor_and_joint_veto(model):
    from study_quad import choose

    signs = np.array([[1, -1, 1, -1], [1, 1, -1, -1], [1, -1, -1, 1]])
    out, loss = model.mix(
        signs, np.array([[400, 400], [0, 400], [0, 0]]), 800, 50, 0, 0.4
    )
    assert loss[0] == 0 and loss[1] > 0
    assert out.min() >= 0 and out.max() <= 100
    rows = np.zeros((4, 6))
    rows[:, 3] = [0, 0.4, 0.5, 0.9]
    other = rows.copy()
    other[3, 4] = 2.1
    assert choose([(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)], [rows, other]) == (2, 3)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_corpus(model):
    from study_quad import ROOT, load, study

    f = next(load())
    b = f.b[:, :3]
    tracking, effort, _ = model.simulate(
        f.body, b, f.rate, f.h, f.ctrl, f.pid, f.pid[None]
    )
    tail = round(0.1 * f.rate)
    for expected, observed in ((b[14:17] - b[21:24], tracking), (b[27:30], effort)):
        np.testing.assert_allclose(
            np.sqrt((expected[..., tail:] ** 2).mean((1, 2))), observed[0], rtol=1e-8
        )
    decisions, motors, terms = study()
    assert (len(decisions), len(motors), len(terms)) == (30, 84, 21)
    for r in decisions:
        if r["mode"] == "transfer":
            assert r["target"] not in r["sources"].split()
    for name, rows in zip(
        ("quad", "rotors", "schedules"), (decisions, motors, terms), strict=True
    ):
        with (ROOT / "data/reference" / f"{name}.csv").open() as stream:
            for saved, row in zip(csv.DictReader(stream), rows, strict=True):
                for key, value in row.items():
                    if isinstance(value, (float, np.floating)):
                        assert value == pytest.approx(float(saved[key]), abs=1e-6)
                    else:
                        assert str(value) == saved[key]
