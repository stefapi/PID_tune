import csv
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import motor_reserve

    return motor_reserve


def test_collective_before_loss(model):
    scale, shift = model.allocate(
        np.array([-10, -20, -70]), np.array([10, 20, 55]), np.array([5, 90, 20])
    )
    np.testing.assert_allclose(scale, [1, 1, 0.8])
    np.testing.assert_allclose(shift, [5, -10, 36])
    assert model.allocate(-10, 10, 20, False)[0] == pytest.approx(0.7)


def test_allocator_matches_four_motor_reference(model):
    rng = np.random.default_rng(109)
    m = SimpleNamespace(mix=0.1, signs=(1, -1, 1, -1))
    b = rng.normal(size=(14, 15, 3))
    b[6:10] = rng.uniform(0, 100, (4, 15, 3))
    mixer = model.Mixer(m, b, 3)
    for k in range(3):
        requested = rng.normal(size=(3, 15)) * 360
        applied = mixer(k, requested)
        raw = b[6:10, :, k][:, None, :] + 0.1 * np.array(m.signs)[:, None, None] * (
            requested - b[2:6, :, k].sum(0)
        )
        c = raw.mean(0)
        amp = np.maximum(1, np.ptp(raw, axis=0) / 100)
        diff = (raw - c) / amp
        output = diff + np.clip(c, -diff.min(0), 100 - diff.max(0))
        adjustment = np.einsum("m,mij->ij", m.signs, output - raw) / 0.4
        np.testing.assert_allclose(applied, requested + adjustment, atol=1e-10)
        np.testing.assert_allclose(
            mixer.data[1, :, :, k],
            np.minimum(output.min(0), 100 - output.max(0)),
            atol=1e-5,
        )


def test_duration_stops_at_boundary(model):
    assert model.longest(np.array([[0, 1, 1], [1, 1, 0]], bool)) == 2
    assert model.longest(np.zeros((2, 5), bool)) == 0


def test_grouped_risk(model):
    d = np.ones((2, 4, 6))
    d[:, 1] *= 0.5
    d[0, 2] *= 2
    d[:, 3, :2] = 2
    r = model.reserve_risk(d, np.repeat([3, 5, 7], 2), 19)
    np.testing.assert_array_equal(r[:3], [0, 0, 1])
    assert 0.6 < r[3] < 0.8
    assert np.isnan(model.reserve_risk(d, np.zeros(6), 19)).all()


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_study(model):
    from study_reserve import study

    folder = Path(__file__).resolve().parents[1] / "data/reference"
    decisions, motors, stress = study()
    assert len(decisions) == 145 and len(stress) == 57
    with (folder / "preferences.csv").open(newline="") as stream:
        for old, row in zip(csv.DictReader(stream), decisions, strict=True):
            assert (
                old["target"] == row["target"] and int(old["candidate"]) == row["v18"]
            )
            if row["v19"]:
                assert row["v19_risk"] <= 0.1
    for name, data in (
        ("reserve", decisions),
        ("authority", motors),
        ("stress", stress),
    ):
        with (folder / f"{name}.csv").open(newline="") as stream:
            for expected, actual in zip(csv.DictReader(stream), data, strict=True):
                for k, v in actual.items():
                    if (
                        v is None
                        or isinstance(v, (float, np.floating))
                        and not np.isfinite(v)
                    ):
                        assert not expected[k]
                    elif isinstance(v, str):
                        assert v == expected[k]
                    else:
                        assert v == pytest.approx(float(expected[k]), abs=1e-6)


def test_thrust_and_pid_limits(model):
    points = np.linspace(0, 100, 201)
    for factor in (0.0, 0.2, 0.4, 1.0):
        np.testing.assert_allclose(
            model.inverse_thrust(model.thrust_curve(points, factor), factor),
            points,
            atol=1e-8,
        )
    b = np.zeros((14, 1, 1))
    b[6:10] = model.thrust_curve(50.0, 0.4)
    m = SimpleNamespace(mix=0.11, signs=(1, -1, 1, -1))
    mixer = model.Mixer(m, b, 1, config=model.Config(0.4, 400))
    np.testing.assert_allclose(mixer(0, np.array([[500.0]])), 400)
    assert mixer.data[3, 0, 0, 0] == pytest.approx(20)


def test_same_motor_demand_is_identity(model):
    m = SimpleNamespace(mix=0.11, signs=(1, -1, 1, -1))
    b = np.zeros((14, 1, 1))
    b[6:10, 0, 0] = [5, 15, 62, 90]
    b[2] = 30
    mixer = model.Mixer(m, b, 1, config=model.Config(0.4, 800))
    np.testing.assert_allclose(mixer(0, np.array([[30.0]])), 30)
    assert mixer.data[1, 0, 0, 0] == pytest.approx(5.0)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_logged_outputs(model):
    from check_mixer import check

    rows = list(check())
    assert len(rows) == 7
    with (Path(__file__).resolve().parents[1] / "data/reference/mixer.csv").open(
        newline=""
    ) as stream:
        for expected, row in zip(csv.DictReader(stream), rows, strict=True):
            assert row["source"] == expected["source"]
            assert row["configured_rmse"] == pytest.approx(
                float(expected["configured_rmse"]), abs=1e-6
            )
            assert row["configured_rmse"] <= row["linear_rmse"]
