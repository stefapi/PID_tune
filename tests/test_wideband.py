import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import wideband

    return wideband


def filters(model):
    gyro = model.Stage("gyro_lpf2", "LPF2", "PT1", True, "", (), 8000, 800)
    d = model.Stage("dterm_lpf2", "LPF2", "PT3", True, "", (), 4000, 120)
    return model.Filters(gyro, d)


def test_lpf_ratios_and_no_double_filter(model):
    from joint_loop import Loop

    hz = np.arange(5, 61)
    original = filters(model)
    g = np.broadcast_to(np.eye(3), (len(hz), 3, 3)).astype(complex)
    loop = Loop(g, np.ones((3, 3, len(hz)), complex), np.zeros((3, len(hz))))
    from dataclasses import make_dataclass

    bank = make_dataclass("Bank", ["hz", "loops"])(hz, [loop])
    identity = model.adjusted(bank, original, original).loops[0]
    np.testing.assert_allclose(identity.g, g)
    np.testing.assert_allclose(identity.pid, loop.pid)
    new = next(original.grid())
    update = model.adjusted(bank, original, new).loops[0]
    np.testing.assert_allclose(update.pid[:2], loop.pid[:2])
    np.testing.assert_allclose(
        update.pid[2, 0] * original.d.transfer(hz), new.d.transfer(hz)
    )
    np.testing.assert_allclose(
        update.g[:, 1, 1] * original.gyro.transfer(hz), new.gyro.transfer(hz)
    )
    assert np.all(loop.pid == 1)


def test_motor_replay_matches_direct_sum(model, monkeypatch):
    rng = np.random.default_rng(42)
    current = filters(model)
    new = next(current.grid())
    pid = np.full((3, 3), 40)
    f = SimpleNamespace(rate=2000, pid=pid)
    b = rng.normal(size=(36, 8, 1024))
    signs = np.array([[1, 1, -1, -1], [1, -1, 1, -1], [1, -1, -1, 1]])
    monkeypatch.setattr(
        model, "controller", lambda f, b, hz, s: rng.normal(size=(3, 3, len(hz))) + 1j
    )
    replay = model.Noise(f, b, signs)
    np.testing.assert_allclose(replay.change(pid, current, current), 0, atol=1e-10)
    r, y, u, _ = model.signals(b, f.rate, replay.hz, signs)
    gyro, d = current.relative(new, replay.hz)
    p, i, der = replay.coeff[:, :, None]
    target = pid + 2
    delta = 1.05 * ((p + i) * (r - gyro * y) - der * d * gyro * y) - (
        (p + i) * (r - y) - der * y
    )
    expected = 100 * (
        np.linalg.norm(u + delta, axis=(1, 2)) / np.linalg.norm(u, axis=(1, 2)) - 1
    )
    np.testing.assert_allclose(replay.change(target, current, new), expected)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_corpus(model):
    from study_physical import read
    from study_wideband import FILES, study

    results = study()
    coverage, stages, search, validation, changes = results
    assert len(coverage) == 84 and len(stages) == 70 and len(changes) == 12
    assert all(r["supported"] <= r["repeat"] <= r["bins"] for r in coverage)
    winners = [r for r in search if r["selected"]]
    for r, v in zip(winners, validation, strict=True):
        assert r["eligible"] and r["refined"] and r["noise"] <= 1e-8
        assert all(r[k] == v[k] for k in ("flight", "pid", "gyro_hz", "d_hz"))
    for name, rows in zip(FILES, results, strict=True):
        for saved, row in zip(read(name), rows, strict=True):
            for k, v in row.items():
                if isinstance(v, str):
                    assert saved[k] == v
                else:
                    assert v == pytest.approx(float(saved[k]), abs=1e-7)
