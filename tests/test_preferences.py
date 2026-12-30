import csv
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import preferences

    return preferences


def test_style_and_profiles(model):
    b = np.zeros((1, 5, 100))
    assert model.style(b, 1000) == 0
    b[0] = np.arange(100) * 0.3
    assert model.style(b, 1000) == pytest.approx(0.5)
    w = model.preferences(0.5)
    np.testing.assert_allclose(w["auto"], np.mean([w["precision"], w["response"]], 0))
    assert all(sum(a) == pytest.approx(1) for a in w.values())


def test_same_candidate_required_for_each_source_and_fold(model):
    x = np.zeros((4, 2, 6))
    x[1, :, 1] = 2
    x[2, :, 3] = 2
    x[3, :, 4] = 1
    a = model.Evidence(x, np.ones(4, bool))
    weights = model.preferences(0)
    for i, k in enumerate(("precision", "response", "damping"), 1):
        assert model.select([a], weights[k])[0] == i
    b = model.Evidence(x.copy(), np.array([True, False, True, False]))
    b.values[2, 1, 5] = -1.01
    assert model.select([a, b], weights["precision"]) == (0, 0)


def test_calibration_excludes_every_axis_of_target_and_balances_logs(model):
    e = model.Example
    examples = [e("target", "auto", 2, False), e("a", "auto", 2, True)] * 20
    examples.extend(
        [
            e("b", "auto", 2, False),
            e("b", "auto", 0.2, True),
            e("a", "precision", 2, False),
        ]
    )
    p, baseline, n = model.calibrate(examples, "target", "auto", 2)
    assert (p, baseline, n) == (0.5, 0.625, 2)
    assert model.calibrate([], "target", "auto", 2) == (0.5, 0.5, 0)


def test_rebase_preserves_absolute_pid_response(model):
    from differential import Loop

    ctrl = np.array([[1.0, 2.0], [0.2, 0.3], [0.1j, 0.2j]])
    gain = np.array([0.1 + 0.2j, 0.2 + 0.1j])
    loop = Loop(*ctrl, gain, np.ones(2))
    from separation import Separation

    m = Separation(np.array([5, 10]), ctrl, None, None, None, np.ones(2), loop)
    s = np.array([1.2, 0.8, 0.6])
    rebased = model.rebase(m, s)
    np.testing.assert_allclose(
        rebased.baseline.injection, loop.injection + loop.variation(s)
    )


def test_target_cannot_vote(model):
    from study_preferences import decide

    f = SimpleNamespace(profile=SimpleNamespace(name="a"))
    for names in (["a", "b"], ["b", "b"], ["b"]):
        with pytest.raises(ValueError):
            decide(f, [SimpleNamespace(name=n) for n in names], "transfer")


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_decisions(model, monkeypatch):
    import study_preferences as bench

    rows = bench.study()
    assert len(rows) == 145
    with (Path(__file__).resolve().parents[1] / "data/reference/preferences.csv").open(
        newline=""
    ) as stream:
        for expected, row in zip(csv.DictReader(stream), rows, strict=True):
            for k, v in row.items():
                if v is None or isinstance(v, float) and not np.isfinite(v):
                    assert expected[k] == ""
                elif isinstance(v, str):
                    assert v == expected[k]
                else:
                    assert v == pytest.approx(float(expected[k]), abs=0.00000051)
            if row["mode"] == "transfer":
                assert row["target"] not in row["sources"].split()
                if row["candidate"]:
                    assert row["cross_confidence"] in (0.25, 0.5, 0.75)
    monkeypatch.setattr(bench, "references", lambda _: pytest.fail("CHIRP access"))
    for actual, free in zip(rows, bench.study(free_only=True), strict=True):
        assert "test_pass" not in free
        for key in ("candidate", "confidence", "cross_votes", "margin"):
            assert actual.get(key) == free.get(key)
