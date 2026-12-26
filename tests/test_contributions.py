"""Numerical checks for individual gestures and exclusions."""

import numpy as np
import pytest

from pid_tune.analysis.contributions import contributions
from pid_tune.blackbox.settings import resolve


def measure(target, gyro, *, terms=None, others=None, cuts=(), limit=None, weight=None):
    pairs = np.ones(len(target) - 1, dtype=bool)
    pairs[list(cuts)] = False
    return contributions(
        np.arange(len(target)) * 1000,
        7,
        target,
        gyro,
        pairs,
        terms or {},
        others or {},
        1000,
        weight,
        limit,
    )


def test_absent_zero_invalid_and_measured_ff():
    x = np.zeros(120)
    x[10:100] = 150
    for terms, state, peak in [
        ({}, "absent", None),
        ({"F": np.zeros(120)}, "zero", 0),
        ({"F": np.full(120, np.nan)}, "invalid", None),
        ({"F": -x}, "active", -150),
    ]:
        result = measure(x, x, terms=terms, weight=0)
        assert result.terms[-1].state == state and result.ff_weight == 0
        (attack,) = result.gestures
        assert attack.f_peak == peak
        assert attack.kind == "attack" and attack.delta == 150
        assert (attack.span.first, attack.span.stop) == (16, 18)
    assert not measure(x, x, cuts=[9]).gestures


@pytest.mark.parametrize("sign", [-1, 1])
def test_stop_rebound_d_opposition_and_gap(sign):
    x = np.zeros(140)
    x[:50] = sign * 130
    gyro = x.copy()
    gyro[60] = -sign * 12
    d = -np.diff(gyro, prepend=gyro[0])
    result = measure(x, gyro, terms={"D": d})
    (stop,) = result.gestures
    assert stop.kind == "stop" and stop.rebound == 12
    assert stop.d_peak == sign * 130 and result.opposition == 1
    assert stop.transition_us == 1000 and stop.span.duration_us == 51000
    assert not measure(x, gyro, cuts=[76]).gestures


def test_persistent_error_and_return_to_baseline():
    gyro = np.zeros(220)
    gyro[10:100] = -8
    i = np.zeros_like(gyro)
    i[20:100] = 97
    result = measure(np.zeros_like(gyro), gyro, terms={"I": i}, limit=100)
    (drift,) = result.gestures
    assert drift.kind == "drift" and drift.error_mean == 8
    assert drift.i_delta == 97 and drift.i_residual == 0
    assert result.near_limit_us == 79000
    short = measure(gyro * 0, gyro, terms={"I": i}, cuts=[150])
    assert short.near_limit_us is None and short.gestures[0].i_residual is None
    for raw, expected in [("100", 100), ("0", None), ("-10", None)]:
        assert (
            resolve({"iterm_limit": raw}, "2025.12.x")["iterm_limit"]["value"]
            == expected
        )


def test_power_and_missing_samples():
    t = np.arange(1000) / 1000
    d = 4 * np.sin(2 * np.pi * 200 * t) + 10 * np.sin(2 * np.pi * 40 * t)
    result = measure(t, t, terms={"D": d})
    assert result.windows == 4 and result.band_power == pytest.approx(8, abs=0.001)
    assert result.terms[2].rms == pytest.approx(np.sqrt(np.trapezoid(d**2, t) / t[-1]))
    d[249] = np.nan
    partial = measure(t, t, terms={"D": d})
    assert partial.windows == 3 and partial.terms[2].duration_us == 997000
    assert measure(t, t, terms={"D": d}, cuts=range(100, 999, 100)).band_power is None


def test_isolation_uses_both_other_commands_and_masks_weak_response():
    x = np.ones(101) * 150
    y = x / 10
    others = {"pitch": (y, y), "yaw": (x * 0, -y)}
    result = measure(x, x, others=others)
    assert [t.ratio for t in result.transverse] == pytest.approx([0.1, 0.1])
    assert result.transverse[0].command == 15
    assert measure(x, y, others=others).transverse[0].ratio is None
    assert not measure(x, x, others={"pitch": (y, y)}).isolation_available
    others["yaw"] = (x * 0.21, -y)
    mixed = measure(x, x, others=others)
    assert not mixed.transverse and mixed.simultaneous_us == 100000
    others["yaw"] = (x * 0, -y)
    assert not measure(x, x, others=others, cuts=[45, 75]).transverse
