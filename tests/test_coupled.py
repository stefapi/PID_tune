import csv
import os
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
SIGNS = np.array([[-1, -1, 1, 1], [1, -1, 1, -1], [1, -1, -1, 1]])


@pytest.fixture
def bench(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import study_coupled

    return study_coupled


def test_joint_mixer(bench):
    b = np.zeros((20, 4, 512))
    b[17:] = np.random.default_rng(42).normal(size=(3, 4, 512))
    b[18] += 3 * b[17]
    b[6:10] = 50 + 0.1 * np.einsum("jm,jwt->mwt", SIGNS, b[17:])
    np.testing.assert_array_equal(bench.mixer(b), SIGNS)
    b[19] = b[17]
    with pytest.raises(ValueError, match="ambiguous"):
        bench.mixer(b)


def test_constraints_and_context(bench):
    from coupled import envelope, regression

    x = np.eye(8, dtype=complex)[:, None, :] * (1 + 1j)
    target = 3 * x[0] - x[4] + x[5]
    w = regression(x, target, "combined")
    assert w[0] == 1 and w[4] == 0 and w[5] > 0
    assert not regression(x, target, "coupling")[4:].any()
    z = np.arange(20.0)[:, None]
    env = envelope(z, np.expm1(z[:, 0] / 10))
    assert env.predict(z)[-1] > env.predict(z)[0]
    assert env.predict(z * 100)[-1] == env.predict(z * 1000)[-1]


def test_cross_response_and_no_measured_feedback(bench):
    from coupled import TERMS, Body, Fit
    from propulsion import Model, replay

    fits = []
    blocks = []
    for j in range(3):
        model = Model(
            1000,
            0.1,
            0.02,
            0.01,
            40000,
            3 + j,
            (1.0, 12.0, 0.005),
            (0.5, 0.5),
            0.002,
            tuple(SIGNS[j]),
            1,
            1,
            1,
        )
        w = np.zeros((len(bench.VARIANTS), len(TERMS)))
        if j == 1:
            w[-1, TERMS.index("cross2")] = 5000
        fits.append(Fit(j, Body.baseline(model), SIGNS, w))
        b = np.zeros((20, 1, 512))
        b[6:10] = 50
        b[10:14] = 1000
        b[14] = 10 * np.cos(np.arange(512) * 0.07)
        b[0] = b[14 + j]
        blocks.append(b)
    result, clip = bench.simulate(fits, blocks)
    assert not clip.any()
    reference = replay(fits[0].body.model, blocks[0], [(1, 1, 1)])[0]
    np.testing.assert_allclose(result[0, 0], reference[0], atol=1e-10)
    assert not result[1, 0].any()
    assert not result[1, -1, 0, :4].any()
    assert result[1, -1, 0, 4] != 0
    blocks[1][10] += blocks[1][14]
    pred = fits[1].predict(blocks[1])
    for b in blocks:
        b[1, :, 1:] = 100
    np.testing.assert_array_equal(fits[1].predict(blocks[1]), pred)
    np.testing.assert_array_equal(bench.simulate(fits, blocks)[0], result)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_coupling(bench):
    rows = list(bench.study())
    assert len(rows) == 44 * 4
    local = [r for r in rows if r["source"] == r["target"]]
    assert len(local) == 80 and all(r["folds"] == 5 for r in local)
    assert sum(r["rmse"] != "" for r in local) == 18 * 4
    variants = {"roll": "v3", "pitch": "individual", "yaw": "reaction"}

    def key(r):
        return r["source"], r["target"], r["axis"]

    for same, name in [(True, "airframe.csv"), (False, "airframe-transfer.csv")]:
        with (ROOT / "data/reference" / name).open() as f:
            baseline = {
                key(r): r
                for r in csv.DictReader(f)
                if r["variant"] == variants[r["axis"]]
                and (r["source"] == r["target"]) == same
            }
        group = [
            r
            for r in rows
            if r["variant"] == "v4" and (r["source"] == r["target"]) == same
        ]
        assert {key(r) for r in group} == baseline.keys()
        for r in group:
            ref = baseline[key(r)]
            assert r["error"] == pytest.approx(
                float(ref["accel_error"]), abs=0 if same else 0.01
            )
            if same:
                assert r["cv"] == float(ref["cv_error"])
        assert sum(r["context"] < r["pilot"] for r in group) > len(group) / 2
