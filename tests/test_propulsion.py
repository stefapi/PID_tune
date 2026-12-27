"""Research only. No flight settings or calibration are exported."""

import os
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


@pytest.fixture
def bench(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import study_propulsion

    return study_propulsion


@pytest.fixture
def model(bench):
    from propulsion import Model

    return Model(
        1000,
        0.1,
        0.02,
        0.01,
        40000,
        3,
        (1.0, 12.0, 0.005),
        (0.5, 0.5),
        0.002,
        (-1.0, 1.0, -1.0, 1.0),
        1,
        1,
        1,
    )


def test_discrete_loop_matches_temporal_replay(bench, model):
    n = 256
    r = np.sin(2 * np.pi * 5 * np.arange(n * 16) / n)
    blocks = np.zeros((14, 1, len(r)))
    blocks[0] = r
    blocks[6:10] = 50
    scales = [(1, 1, 1), (1.2, 0.85, 1.3)]
    y, clipped, _ = bench.replay(model, blocks, scales)
    assert not clipped.any()
    for output, scale in zip(y, scales, strict=True):
        assert model.radius(scale) < 1
        actual = np.fft.rfft(output[0, -n:])[5] / np.fft.rfft(r[-n:])[5]
        predicted = model.transfer(np.array([5 * model.rate / n]), scale)[1]
        np.testing.assert_allclose(actual, predicted, rtol=1e-8)
    assert model.radius((200, 1, 1)) > 1
    blocks[0] *= 10000
    assert bench.replay(model, blocks, scales)[1].any()


def test_windows_isolate_excluded_sections(bench):
    n = 20000
    rng = np.random.default_rng(7)
    values = {f"{k}[0]": rng.normal(size=n) for k in bench.FIELDS}
    for i in range(4):
        values[f"motorPercent[{i}]"] = np.full(n, 30.0)
        values[f"eRPM[{i}]"] = np.full(n, 500.0)
    values["motorMargin"] = np.full(n, 25.0)
    values["motorMargin"][10000:11000] = 0
    data = SimpleNamespace(
        session={
            "measured_hz": 1000,
            "free_flight_ranges": [[0, 4000], [8000, n]],
            "chirp": [{"start": 4000, "end": 8000}],
            "flight_segments": [],
        },
        values=values,
        time=np.arange(n) * 1000,
    )
    a, groups = bench.windows(data, 0)
    assert a.shape[1] >= 10
    for v in values.values():
        v[4000:8000] *= 4000
        v[10000:11000] *= 4000
    b, g = bench.windows(data, 0)
    np.testing.assert_equal(a, b)
    np.testing.assert_equal(groups, g)
    with pytest.raises(ValueError, match="ambiguous"):
        bench.identify(a, data.session, "roll")
    data.session["free_flight_ranges"] = [[0, n]]
    with pytest.raises(ValueError, match="overlap"):
        bench.windows(data, 0)
    del values["eRPM[2]"]
    with pytest.raises(ValueError, match="channels"):
        bench.windows(data, 0)


def test_screening_rejects_unsound_ensemble(bench, model):
    b = np.zeros((14, 3, 512))
    b[6:10] = 50
    b[0, :, 100:200] = 12
    unstable = replace(model, pid=(200, 12, 0.005))
    assert unstable.radius() > 1
    assert bench.screening([model, unstable], b, b, [30, 60, 20]) == (0, "", "")


def test_regime_selection_does_not_read_test_for_training(bench):
    b = np.zeros((14, 12, 512))
    b[6:10] = 30
    b[0, :, 100:300] = 30
    train = np.arange(12) < 8
    b[6:10, 0] = 10
    selected = bench.grouped(b, train)
    assert selected.sum() == 7 and not selected[0]
    b[:, ~train] = 1e6
    np.testing.assert_equal(selected, bench.grouped(b, train))


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_corpus(bench):
    rows = list(bench.study())
    physical = [
        r for r in rows if r["source"] == r["target"] and r["variant"] == "physical"
    ]
    assert len(physical) == 20
    assert len({r["source"] for r in physical}) == 7
    assert all(
        r["mix_fit"] > 0.9 and r["test"] and r["tracking_bins"] for r in physical
    )
    assert all(r["delta_error_pct"] == "" for r in physical)
    for variant in ("physical", "regime", "instrumental"):
        changed = [
            r
            for r in rows
            if r["variant"] == variant
            and r["source"] != r["target"]
            and r["delta_error_pct"] != 100
        ]
        assert len(changed) == 8 and all(r["delta_bins"] > 0 for r in changed)


def test_recover_known_mixer_and_rotor(bench, model, monkeypatch):
    import propulsion

    stage = SimpleNamespace(
        key="dterm_lpf2", enabled=True, modeled=True, cutoff=100, kind="PT2"
    )
    monkeypatch.setattr(propulsion, "chain", lambda _: SimpleNamespace(stages=[stage]))
    n = 1024
    t = np.arange(n) / model.rate
    signals = np.zeros((14, 8, n))
    r, y, p, i, d, ff = signals[:6]
    for j in range(len(r)):
        r[j] = np.sin(2 * np.pi * (10 + 3 * j) * t)
    signals[6:10] = 50
    y[:] = bench.replay(model, signals, [(1, 1, 1)])[0][0]
    p[:] = model.pid[0] * (r - y)
    i[:] = model.pid[1] * np.cumsum(r - y, axis=1) / model.rate
    change = np.diff(y, prepend=0, axis=1) * model.rate
    for alpha in model.alphas:
        for k in range(1, n):
            change[:, k] = alpha * change[:, k] + (1 - alpha) * change[:, k - 1]
    d[:] = -model.pid[2] * change
    drive = model.mix * (p + i + d + ff)
    speed = np.zeros_like(drive)
    pole = np.exp(-1 / (model.rate * model.tau))
    for k in range(n):
        speed[:, k] = pole * speed[:, k - 1] + (1 - pole) * model.rotor * drive[:, k]
    signs = np.array(model.signs)[:, None, None]
    signals[6:10] += signs * drive
    signals[10:] = 1000 * np.sqrt(1 + signs * speed)
    result = bench.identify(signals, {"measured_hz": model.rate}, "roll")
    assert result.signs == model.signs
    assert result.mix == pytest.approx(model.mix)
    assert result.tau == pytest.approx(model.tau, abs=0.001)
    assert result.rotor == pytest.approx(model.rotor, rel=0.05)
    assert result.mixer_fit > 0.99 and result.rotor_fit > 0.98
