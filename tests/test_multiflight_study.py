import csv
import os
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import multiflight

    return multiflight


def test_recover_shared_loop_without_target_data(model):
    target = model.Profile(
        "T", ("craft", "fc", "fw"), "roll", 2000.0, np.array([40, 65, 21]), ()
    )
    hz = np.arange(6, 61, 2)
    s = 2j * np.pi * hz
    h = model.family(hz)[1456]
    c = np.array([np.ones_like(s), 20 / s, 0.003 * s / (1 + 0.002 * s)])
    plant = h / (c[0] + c[1] - h * c.sum(0))

    def source(name, pid, n):
        profile = replace(target, name=name, pid=np.array(pid))
        p, i, d = c * (profile.pid / target.pid)[:, None]
        gain = plant / (1 + plant * (p + i + d))
        loop = model.Loop(p, i, d, gain, np.ones(len(hz)))
        return model.Evidence(profile, hz, loop, n, (loop,) * 5)

    a = source("a", [36, 74, 14], 40)
    b = source("b", [55, 51, 24], 100)
    for pool in ([a, b], [b, a], [a, replace(b, count=10000)]):
        fitted = model.identify(pool, target)
        np.testing.assert_allclose(fitted.injection, h)
        delta = model.consensus_delta(pool, target, a.profile)
        np.testing.assert_allclose(delta, h - a.loop.injection, atol=1e-12)
    for pool in (
        [a, a],
        [a, replace(b, profile=target)],
        [a, replace(b, profile=replace(b.profile, filters=("other",)))],
    ):
        with pytest.raises(ValueError):
            model.identify(pool, target)
    with pytest.raises(ValueError):
        replace(target, pid=np.array([40, 65, 0]))


def test_multiflight_veto(model):
    from multiflight_search import select

    def trial(values):
        return SimpleNamespace(
            temporal=np.array([0.0, 2.0, 3.0]),
            spectral=np.array([0.0, 1.0, 3.0]),
            injection=np.array(values),
            admissible=np.ones(3, bool),
        )

    a = trial([0.0, 1.0, 2.0])
    b = trial([0.0, 1.0, -2.0])
    assert select([a])[0] == (2, 2)
    assert select([a, b])[0] == (1, 2)
    b.admissible[1] = False
    assert select([a, b])[0] == (0, 2)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_flight_holdouts(model):
    from study_multiflight import study

    rows = list(study())
    assert len(rows) == 36
    with (ROOT / "data/reference/differential.csv").open() as f:
        baseline = {
            (r["source"], r["target"], r["axis"]): float(r["consensus"])
            for r in csv.DictReader(f)
            if r["changed"] == "1"
        }
    for r in rows:
        sources = r["sources"].split()
        assert r["target"] not in sources and r["anchor"] in sources
        assert r["n"] == len(set(sources))
        assert np.isfinite(r["acro"]) and np.isfinite(r["chirp"])
        if r["n"] == 1 and r["changed"]:
            assert r["consensus_delta"] == pytest.approx(
                baseline[r["anchor"], r["target"], r["axis"]], abs=0.000051
            )
    assert sum(r["changed"] for r in rows if r["n"] == 2) == 8
    search = list(study(search=True))
    assert len(search) == 27
    for r in search:
        assert r["target"] not in r["sources"].split()
        assert r["joint"] <= r["acro_ok"] <= r["temporal"] <= r["candidates"]
        assert bool(r["change"]) == ("pass" in r)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_individual_sweeps_and_filter_control(model):
    from audit_multiflight import study

    with (ROOT / "data/reference/multiflight.csv").open() as f:
        scores = {
            (r["target"], r["axis"], r["anchor"], r["n"]): float(r["consensus_delta"])
            for r in csv.DictReader(f)
            if r["changed"] == "1"
        }
    rows = list(study())
    assert len(rows) == len(scores) + 6
    for r in rows:
        assert 0 <= r["wins"] <= 4 and r["best"] <= r["worst"]
        if r["method"] == "PID+LPF2":
            assert "flipmini" in r["anchor"] and "flipmini" in r["target"]
        else:
            assert r["mean_curve"] == pytest.approx(
                scores[r["target"], r["axis"], r["anchor"], r["method"]], abs=0.00001
            )
