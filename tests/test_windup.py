import csv
import os
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import windup

    return windup


def controller(model):
    return model.Controller(
        model.Config(0.4, 800),
        (800, 800, 600),
        0.00025,
        6,
        40,
        (50, 50, 50),
        0.15,
        640,
        13,
    )


def test_idle_relax_and_windup(model):
    c = controller(model)
    b = np.zeros((20, 2, 100))
    b[6:10] = 50
    b[6, 0, 21] = 0
    b[10:14] = 360
    b[10, 0, 20:] = 36
    b[0, :, 20:] = 300
    signs = np.array([[1, -1, 1, -1], [1, 1, -1, -1], [1, -1, -1, 1]])
    sim = model.Replay(c, b, 2000, signs)
    assert sim.idle[0, 20] == pytest.approx(0.15)
    assert sim.idle[0, 21] == 0 < sim.estimated[0, 21]
    assert not sim.idle[1].any()
    assert sim.relax[0, 20] == 0 and sim.relax[0, -1] > 0.6
    assert (replace(c, cutoff=0).histories(b, 2000)[1] == 1).all()
    sim.expand(6)
    np.testing.assert_allclose(sim.drive(20, 100), [85, 100] * 3)
    assert (sim.integrate(20, 12, -100) == 12).all()
    assert (sim.integrate(0, 630, 20) == 640).all()
    assert (sim.integrate(0, -630, -20) == -640).all()
    with pytest.raises(ValueError):
        c.histories(b, 3000)


def test_cost_changes_ranking_and_can_abstain(model):
    from preferences import WEIGHTS, Evidence

    e = Evidence(
        np.broadcast_to(np.array([0, 0.6, 0.4])[:, None, None], (3, 2, 6)),
        np.ones(3, bool),
    )
    w = WEIGHTS["balanced"]
    assert model.choose([e], w, 0) == 1
    assert model.choose([e], w, np.array([0, 0.4, 0])) == 2
    assert model.choose([e], w, np.array([0, 1, 1])) == 0


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_study(model):
    from study_windup import study

    rows, contacts = study()
    assert len(rows) == 145
    assert len(contacts) == 60
    assert any(r["full"] and r["demand"] for r in contacts)
    with (
        Path(__file__).resolve().parents[1] / "data/reference/windup.csv"
    ).open() as stream:
        for expected, actual in zip(csv.DictReader(stream), rows, strict=True):
            for field in (
                "target",
                "axis",
                "mode",
                "preference",
                "v19",
                "uncosted",
                "v20",
                "v20_pass",
            ):
                assert expected[field] == str(actual.get(field, ""))
            if actual["v20"]:
                assert float(expected["v20_cost"]) == pytest.approx(
                    actual["v20_cost"], abs=1e-7
                )
    for r in rows:
        if r["mode"] == "transfer" and r["v20"]:
            assert r["target"] not in r["sources"].split()
        if r["v20"]:
            assert r["v20_pass"] in (0, 1)
            assert r["v20_cost"] >= 0


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_rails(model):
    from check_windup import audit

    rows = list(audit())
    assert len(rows) == 7
    assert sum(r["contact"] for r in rows) == 46572
    assert sum(r["full"] for r in rows) == 123
    assert all(r["bounded_rmse"] <= r["dynamic_rmse"] for r in rows)
