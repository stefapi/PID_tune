import csv
import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import fusion

    return fusion


def test_weights_respect_dispersion_ties_and_missing(model):
    a = np.ones((6, 4), complex)
    b = a.copy()
    b[1:, 0] += 1j * np.arange(5)
    b[0, 2] = np.nan
    a[1, 3] = np.nan
    w = model.weights(a, b)
    assert 0.9 < w[0] < 1
    np.testing.assert_allclose(w[1:], [0.5, 1, 0])
    np.testing.assert_allclose(w + model.weights(b, a), 1)
    np.testing.assert_allclose(model.mix(a[0], b[0], w), 1)


def test_pilot_and_disturbance_against_explicit_loop(model):
    ctrl = np.array([[0.4, 0.5], [0.1, 0.2], [0.02j, 0.03j]])
    g = np.array([0.5 - 0.4j, 0.1 - 0.2j])
    r = np.array([[3.0, 2.0], [1.0, 0.0]])
    ff = 0.3 * r
    external = np.array([[0.1, 0.2], [0.3, 0.4]])
    den = 1 + g * ctrl.sum(0)
    y = (g * ((ctrl[0] + ctrl[1]) * r + ff) + external) / den
    fft = np.stack([r, y, r, r, r, ff])
    scale = np.array([1.05, 0.95, 1.02])
    result = model.response(ctrl, g / den, fft, scale)
    np.testing.assert_allclose(result.pilot + result.residual, y)
    p, i, d = ctrl * scale[:, None]
    np.testing.assert_allclose(
        result.commanded + result.disturbed,
        (g * ((p + i) * r + ff) + external) / (1 + g * (p + i + d)),
    )
    np.testing.assert_allclose(
        model.response(ctrl, g / den, fft, np.ones(3)).scores(r), 0, atol=1e-10
    )


def test_choose_checks_every_fold_and_criterion(model):
    gains = np.ones((5, 6, 3))
    gains[0] = 0
    gains[2:] = 5
    gains[2, -1, 1] = -2.01
    gains[3, 1, 0] = np.nan
    safe = np.array([True, True, True, True, False])
    assert model.choose(gains, safe) == 1
    safe[1] = False
    assert model.choose(gains, safe) == 0


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_real_frozen_choices(model, monkeypatch):
    import study_fusion as bench

    folder = Path(__file__).resolve().parents[1] / "data/reference"
    summaries, rows, pairs = bench.study()
    assert len(summaries) == 20 and len(pairs) == 72
    for name, data in (("responses", summaries), ("relative", rows), ("fusion", pairs)):
        with (folder / f"{name}.csv").open(newline="") as stream:
            for expected, actual in zip(csv.DictReader(stream), data, strict=True):
                for k, v in actual.items():
                    if v is None or isinstance(v, float) and not np.isfinite(v):
                        assert not expected[k]
                    elif isinstance(v, str):
                        assert expected[k] == v
                    else:
                        assert v == pytest.approx(float(expected[k]), abs=0.00000051)
    monkeypatch.setattr(bench, "references", lambda _: pytest.fail("CHIRP access"))
    free, alternatives, transfers = bench.study(free_only=True)
    assert not transfers
    for a, b in zip(summaries, free, strict=True):
        assert all(a[k] == b[k] for k in ("v8", "v16", "equal", "v17"))
    for a, b in zip(rows, alternatives, strict=True):
        assert a["methods"] == b["methods"]
        assert "passed" not in b
