import numpy as np
import pytest

from pid_tune.analysis.stop_response import band_change, measure


@pytest.mark.parametrize("rate", [1000, 2000, 4000, 8000])
@pytest.mark.parametrize("direction", [-1, 1])
def test_oriented_integral_and_new_command(rate, direction):
    t = np.arange(0, 310000, 1000000 // rate)
    x = np.where(t >= 70000, -200.0, 0.0) * direction
    y = np.where(t >= 70000, -500.0, 100.0) * direction
    r = measure(t, x, y, {}, 0, direction)
    assert r.command == -200 * direction and r.end == "command"
    assert r.duration_ms == 70
    assert r.trace.integral[rate // 20] == pytest.approx(5)
    assert r.maximum_deg == pytest.approx(7)
    assert r.rms == pytest.approx(100)
    assert not r.rebound and not r.inverse_dps
    assert r.settled_ms is None and r.margin is None


def test_same_peak_before_and_after_command():
    t = np.arange(310) * 1000
    x = np.where(t >= 70000, -80.0, 0.0)

    def case(start, length):
        gyro = np.where((t >= start) & (t < start + length), -50.0, 0.0)
        return measure(t, x, gyro, {}, 0, 1)

    early = case(60000, 10000)
    late = case(70000, 10000)
    assert early.rebound and early.inverse_dps == 50 and early.inverse_ms == 60
    assert not late.rebound and late.inverse_ms is None
    assert late.trace.gyro.min() == -50
    assert not case(60000, 9000).rebound
    assert early.maximum_deg == 0 and early.overshoot_deg > 0
    assert early.settled_ms is None and late.settled_ms == 0


def test_settling_requires_last_40ms_and_stable_command():
    t = np.arange(301) * 1000
    x = np.zeros(301)
    x[60:69] = 41
    y = x.copy()
    y[209] = -21
    r = measure(t, x, y, {}, 0, 1)
    assert r.complete and r.settled_ms == 210
    y[210] = -21
    assert measure(t, x, y, {}, 0, 1).settled_ms is None
    x[69] = 41
    assert measure(t, x, y, {}, 0, 1).duration_ms == 60


def test_irregular_sampling_boundary_and_missing():
    t = np.array([0, 200, 800, 1300, 2200, 3200]) * 100
    y = t / 1000.0
    x = np.zeros_like(y)
    r = measure(t, x, y, {}, 0, 1)
    assert r.maximum_deg == pytest.approx(31.25)
    assert r.maximum_ms == 250
    assert r.trace.observed_ms[-1] == 250
    assert r.return_deg == 0
    y[3] = np.nan
    r = measure(t, x, y, {}, 0, 1)
    assert r.end == "missing" and r.duration_ms == 80
    r = measure(t[:3], x[:3], y[:3], {}, 0, 1, "break")
    assert r.end == "break" and r.duration_ms == 80
    assert measure(t, x, None, {}, 0, 1) is None


def test_motor_sides_durations_and_overlap():
    t = np.arange(300) * 1000
    x = np.zeros(len(t))
    a = np.full(len(t), 40.0)
    b = a.copy()
    a[10:20] = 2
    b[15:30] = 98
    a[80:89] = 0
    r = measure(t, x, x, {"a": a, "b": b}, 0, 1)
    assert r.margin == 0
    assert r.simultaneous
    assert [(c.side, c.start_ms, c.end_ms) for c in r.contacts] == [
        ("low", 10, 20),
        ("high", 15, 30),
    ]
    b[15:20] = 50
    assert not measure(t, x, x, {"a": a, "b": b}, 0, 1).simultaneous


def test_throttle_band_and_context():
    t = np.arange(1000) * 1000
    x = np.sin(2 * np.pi * 40 * t / 1e6)
    y = np.where(t >= 500000, 3 * x, x)

    def band(rate=1000, anchor=500):
        return band_change("roll", t, x, y, anchor, rate)

    assert band().gyro == pytest.approx((0.5, 4.5), abs=0.001)
    assert band().target == pytest.approx((0.5, 0.5), abs=0.001)
    assert band(170).reason == "nyquist"
    assert band(anchor=249).reason == "short"
    t[400:] += 1000
    assert band().reason == "clock"


def test_inverse_command_within_neutral_is_visible():
    t = np.arange(301) * 1000
    x = np.where((t >= 50000) & (t < 100000), -30.0, 0.0)
    r = measure(t, x, x, {}, 0, 1)
    assert r.complete and r.rms == 0 and r.inverse_held and not r.rebound
    assert r.opposing_input and r.target_at_peak == -30
