import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import joint_loop

    return joint_loop


def test_pilot_and_injection(model):
    g = np.array([[[1, 0.3, 0], [0.2, 0.7, 0], [0, 0, 1.5]]])
    loop = model.Loop(g, np.ones((3, 3, 1)), np.ones((3, 1)))
    ratio = np.ones((3, 3))
    y, u = loop.predict(ratio)
    np.testing.assert_allclose(y, g @ u)
    np.testing.assert_allclose(u, 3 * np.eye(3)[None] - 3 * y, atol=1e-12)
    np.testing.assert_allclose(loop.chirp(ratio), y * 2 / 3)


def test_closed_loop_identification(model):
    hz = np.arange(6, 61, 2)
    g = np.eye(3) / (1 + 0.03j * hz[:, None, None])
    loop = model.Loop(g, np.ones((3, 3, len(hz))) * 0.25, np.ones((3, len(hz))) * 0.1)
    true = model.Loop(g * 1.6, loop.pid * 1.12, loop.ff)
    r = np.random.default_rng(42).normal(size=(3, 17, len(hz)))

    def obs(m):
        return [
            (h @ r.transpose(2, 0, 1)).transpose(1, 2, 0)
            for h in m.predict(np.ones((3, 3)))
        ]

    y, u = obs(true)
    for colored in (True, False):
        fitted, x = model.calibrate(loop, r, y, u, hz, colored, np.zeros(3))
        assert np.all(x[:, 5] >= 0)
        assert np.linalg.norm(obs(fitted)[0] - y) < np.linalg.norm(obs(loop)[0] - y)
        assert np.linalg.norm(obs(fitted)[1] - u) < np.linalg.norm(obs(loop)[1] - u)
    noise = r.copy()
    noise[:, :, 9] *= 100
    precision = model.whiten(noise)
    assert np.all(precision[:, 9] < precision[:, 0])


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_corpus(model):
    from study_joint_loop import FILES, study
    from study_physical import read

    results = study()
    assert list(map(len, results)) == [84, 24, 90, 18]
    _, scores, changes, spread = results
    winners = {}
    for row in scores:
        assert len({row[k] for k in ("source", "target", "witness")}) == 3
        if row["selected"]:
            winners[row["source"], row["target"]] = row["method"]
    assert len(winners) == 6

    def key(r):
        return r["source"], r["target"], r["axis"], r["method"]

    baseline = {key(r): r for r in read("counterfactual")}
    actual = {key(r): r for r in changes}
    for k, row in actual.items():
        s, t, a, m = k
        if m in ("direct", "mimo"):
            assert row["delta_error"] == pytest.approx(
                float(baseline[k]["delta_error"]), abs=1e-7
            )
        if m == "selected":
            assert row["delta_error"] == actual[s, t, a, winners[s, t]]["delta_error"]
    assert sum(r["changed"] for r in spread) == 8
    for name, rows in zip(FILES, results, strict=True):
        for saved, row in zip(read(name), rows, strict=True):
            for k, v in row.items():
                if isinstance(v, str):
                    assert saved[k] == v
                else:
                    assert v == pytest.approx(float(saved[k]), abs=1e-7)
