import os
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def model(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import vibration

    return vibration


def test_conditional_prediction_ignores_test_outputs(model):
    rng = np.random.default_rng(42)
    x = rng.normal(size=(3, 60, 8)) + 1j * rng.normal(size=(3, 60, 8))
    train = np.arange(60) < 40
    y = x * 2 + np.roll(x, 1, axis=0) * 0.3j
    pred = model.residual_model(x, y, train)
    assert np.linalg.norm((pred - y)[:, ~train]) < 0.05 * np.linalg.norm(y[:, ~train])
    y[:, ~train] = 1e6
    np.testing.assert_allclose(pred, model.residual_model(x, y, train))


def test_rpm_and_harmonic_weights(model):
    hz = np.array([0, 200, 400, 600])
    h = {
        "rpm_filter_min_hz": "100",
        "rpm_filter_fade_range_hz": "50",
        "rpm_filter_harmonics": "3",
        "rpm_filter_weights": "100,0,100",
        "rpm_filter_q": "500",
    }
    response = model.rpm_response(hz, np.array([[200.0]]), h, 4000)[0]
    assert abs(response[0] - 1) < 1e-12
    assert max(abs(response[[1, 3]])) < 1e-10
    assert abs(response[2]) > 0.85
    np.testing.assert_allclose(
        model.rpm_response(
            hz, np.array([[90.0]]), {**h, "rpm_filter_harmonics": "1"}, 4000
        ),
        1,
    )
    with pytest.raises(ValueError):
        model.notch(hz, 0, 5, 4000)


def test_notch_uses_previous_frame_and_resets(model):
    h = {
        "dyn_notch_min_hz": "100",
        "dyn_notch_max_hz": "600",
        "dyn_notch_count": "2",
        "dyn_notch_q": "500",
    }
    hz = np.arange(0, 1000, 10)
    amp = np.ones((1, 2, 4, len(hz)))
    amp[0, 0, 0, 20] = 50
    amp[0, 0, 1, 30] = 50
    amp[0, 0, -1, 35] = 100
    response, tracks = model.dynamic_response(hz, amp, h, 4000)
    np.testing.assert_allclose(response[:, :, 0], 1)
    np.testing.assert_allclose(response[:, 1], 1)
    assert abs(response[0, 0, 1, 20]) < 1e-10
    assert abs(response[0, 0, 2, 30]) < 1e-10
    np.testing.assert_array_equal(tracks[0][0, 0], [200, 300, 0])
    assert not tracks[1].any()


def test_front_excludes_dominated_and_invalid(model):
    from study_vibration import choices

    values = np.array(
        [[5, 1, 1], [1, 5, 1], [1, 1, 5], [4, 4, 4], [1, 1, 1], [8, 8, 8]]
    )
    keep, picks = choices(values, [True] * 5 + [False])
    np.testing.assert_array_equal(keep, [True] * 4 + [False] * 2)
    assert picks == {0: ["tracking"], 1: ["quiet"], 2: ["robust"], 3: ["balanced"]}


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="real logs")
def test_corpus(model):
    from study_physical import read
    from study_vibration import FILES, study

    results = study()
    rotors, stages, frontier, checks = results
    assert len(rotors) == 105 and len(stages) == 42
    for name in {r["flight"] for r in rotors}:
        selected = [r for r in checks if r["flight"] == name]
        assert sorted(k for r in selected for k in r["preference"].split()) == [
            "balanced",
            "quiet",
            "robust",
            "tracking",
        ]
        for r in selected:
            assert any(all(r[k] == v for k, v in x.items()) for x in frontier)
            if r["confidence"] == "provisional":
                assert r["passes"] and r["v33"]
    for name, rows in zip(FILES, results, strict=True):
        for saved, row in zip(read(name), rows, strict=True):
            for k, v in row.items():
                if isinstance(v, str):
                    assert saved[k] == v
                else:
                    assert v == pytest.approx(float(saved[k]), abs=1e-7)
