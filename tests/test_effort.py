"""Known delays, broken intervals, missing channels and motor contacts."""

import numpy as np
import pytest

from pid_tune.analysis.effort import alignment, band, motor_limits, summarize


@pytest.mark.parametrize("rate,shift", [(1000, 7), (2000, 22), (1000, 150)])
def test_alignment_fixed_support(rate, shift):
    rng = np.random.default_rng(42)
    x = rng.normal(size=21000) * 80
    y = np.zeros_like(x)
    runs = [(0, 20000), (20100, 21000)]
    for a, b in runs:
        y[a + shift : b] = x[a : b - shift] * 0.75
    y[20000:20100] = 1e8
    fit = alignment(x, y, runs, rate)
    assert fit.frames == 20900 - 2 * round(0.15 * rate)
    assert fit.lag_ms == pytest.approx(1000 * shift / rate)
    assert fit.at_limit == (shift == 150)
    assert fit.aligned_pct == pytest.approx(25)
    assert fit.reduction_pct == pytest.approx(100 * (1 - (fit.residual / fit.raw) ** 2))
    assert not fit.weak


def test_missing_support_weak_input_and_cancellation():
    x = np.arange(1000, dtype=float) * 0.01
    assert alignment(x, x, [(0, 150)], 1000) is None
    assert alignment(x, x, [(0, 1000)], 1000).weak
    assert alignment(x, x * 0, [(0, 1000)], 1000).lag_ms is None
    with pytest.raises(InterruptedError):
        alignment(x, x, [(0, 1000)], 1000, lambda: True)


def test_hann_power_and_missing_d():
    t = np.arange(1024)
    signal = 10 * np.sin(2 * np.pi * 125 * t / 1000)
    ranges = [(0, 1024)]
    assert band(signal, ranges, 500, lambda: False) is None
    e = summarize(
        t * 1000,
        {"gyroADC[0]": signal, "setpoint[0]": signal * 0},
        0,
        "roll",
        ranges,
        1000,
        None,
    )
    assert e.d_band is e.d_rms is e.relative_pct is None
    assert e.gyro_band.median == pytest.approx(10 / np.sqrt(2), rel=1e-4)
    assert e.gyro_band.count == 8
    assert e.timing.lag_ms is None


def test_stop_rebound_and_limits():
    time = np.arange(800) * 1000
    x = np.where(time < 200000, 200.0, 0.0)
    y = x.copy()
    y[220:240] = -50
    v = {
        "setpoint[0]": x,
        "gyroADC[0]": y,
        "motorMin": np.where(time < 400000, 48, 100),
        "motorMax": np.where(time >= 600000, 2047, 100),
    }
    ranges = [(0, 800)]
    limits = motor_limits(v, ranges, {"min": 48, "max": 2047})
    assert limits == (50, 25)
    assert motor_limits(v, ranges, None) is None
    e = summarize(time, v, 0, "roll", ranges, 1000, limits)
    assert e.stops == e.complete == e.rebounds == 1
    excluded = summarize(
        time, v, 0, "roll", ranges, 1000, limits, excluded={("roll", 200)}
    )
    assert excluded.rebounds == excluded.complete == 0
    assert excluded.timing == e.timing
    e = summarize(time, v, 0, "roll", [(0, 300), (300, 800)], 1000, limits)
    assert e.complete == e.rebounds == 0


def test_follow_up_depends_on_supported_energy_not_delay_alone():
    from dataclasses import replace

    from pid_tune.advisor.effort import focus
    from pid_tune.analysis.effort import Timing

    t = Timing(1200, 10, 7, 5, 75)
    assert focus(t, 1000) == "delay"
    assert focus(replace(t, reduction_pct=25), 1000) == "residual"
    assert focus(replace(t, reduction_pct=50), 1000) == "mixed"
    assert focus(replace(t, weak=True), 1000) == "weak"
    assert focus(replace(t, at_limit=True), 1000) == "limit"
    assert focus(replace(t, frames=999), 1000) == "insufficient"
    assert focus(None, 1000) == "insufficient"
