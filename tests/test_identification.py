from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from pid_tune.analysis.identification import (
    Segment,
    benchmark,
    partition,
    predict,
    qualify,
)
from pid_tune.analysis.response import Step


def test_transitive_partition_across_axes_and_touching_contexts():
    def event(start):
        x = np.arange(start, start + 40, dtype=float)
        return SimpleNamespace(
            first=start, stop=start + 40, target=x, gyro=x, time_ms=np.arange(40)
        )

    axes = [
        SimpleNamespace(maneuvers=[event(i) for i in starts])
        for starts in ((0, 20, 90, 130), (55,), (180, 230))
    ]
    a, b, c = partition(axes, 1000)
    np.testing.assert_array_equal(a[0].x, np.arange(60))
    assert a[0].group == b[0].group == a[1].group
    assert a[2].group == 1
    assert [s.role for s in c] == ["validation", "test"]
    for left in a + b + c:
        for right in a + b + c:
            if left.role != right.role:
                assert (
                    left.first + len(left.x) <= right.first
                    or right.first + len(right.x) <= left.first
                )


def test_no_history_across_gaps_and_group_weights():
    one = np.ones(20)
    segments = [
        Segment(0, 0, one, one),
        Segment(0, 30, one, one),
        Segment(1, 60, one, 3 * one),
    ]
    score = predict(segments, np.array([0.0, 0.0, 1.0]), 2)
    assert score.rmse == pytest.approx(np.sqrt(2))
    assert score.spread == pytest.approx(1)
    with pytest.raises(ValueError):
        predict(segments, np.ones(4), 2)


def test_pure_delay_held_out_targets_cannot_change_model():
    rng = np.random.default_rng(2026)
    segments = []
    for g in range(8):
        x = rng.normal(size=512) * 50
        segments.append(Segment(g, g * 512, x, np.r_[np.zeros(3), x[:-3]]))
    results = benchmark(segments, 1000)
    assert set(results) == {"fir", "wiener"}
    fir = results["fir"]
    assert np.argmax(abs(fir.model.impulse)) == 3
    assert fir.test.rmse < 0.1
    assert fir.step.overshoot_pct < 0.1
    assert fir.model.negative_fraction == 0
    assert results["wiener"].model.negative_fraction > 0
    changed = benchmark(
        [replace(s, y=s.x.copy()) if s.role == "test" else s for s in segments], 1000
    )
    for method, alt in changed.items():
        np.testing.assert_array_equal(alt.model.impulse, results[method].model.impulse)
        assert alt.validation == results[method].validation
        assert alt.reasons == ("prediction",) * 3
    assert not benchmark(segments[:3], 1000)


def test_slow_prediction_does_not_authorize_model_dependent_peak():
    a = Step(1, 10, 0, 40)
    spread, reasons = qualify([a, replace(a, overshoot_pct=8)], 20, 4, True, 500)
    assert spread == (0, 8, 0)
    assert reasons == ("", "sensitivity", "")
    assert qualify([a, None], 20, 4, True, 500)[1] == ("plateau_or_threshold",) * 3
    assert qualify([a, a], 3, 4, True, 500)[1] == ("rank",) * 3


def test_consistent_spurious_peak_on_slow_commands():
    model = Step(1, 2.2, 8, 35)
    _, reasons = qualify([model, model], 20, 4, True, 100)
    assert reasons == ("bandwidth", "bandwidth", "")


def test_broadband_damped_positive_control():
    rate = 1000
    rng = np.random.default_rng(42)
    t = np.maximum(0, (np.arange(101) - 3) / rate)
    w = 2 * np.pi * 30
    q = np.sqrt(1 - 0.45**2)
    response = 1 - np.exp(-w * 0.45 * t) * (
        np.cos(w * q * t) + 0.45 / q * np.sin(w * q * t)
    )
    h = np.diff(response, prepend=0.0)
    segments = []
    for group in range(12):
        x = rng.normal(size=1024) * 100
        segments.append(Segment(group, group * 1024, x, np.convolve(x, h)[: len(x)]))
    fit = benchmark(segments, rate)["fir"]
    assert fit.reasons == ("", "", "")
    assert fit.step.overshoot_pct == pytest.approx(20.5, abs=0.2)
    assert fit.test.rmse < fit.delayed_rmse
