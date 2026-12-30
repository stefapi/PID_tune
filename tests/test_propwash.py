"""Known throttle transients, confounders and coverage guards."""

import numpy as np
import pytest

from pid_tune.analysis.events import detect
from pid_tune.analysis.propwash import analyze, measure


def passage(
    *,
    late=1,
    floor=1,
    command_peak=0,
    level=50,
    blocked=False,
    short=False,
    repeat=False,
    broken=False,
):
    t = np.arange(6000) * 1000
    k = 4000
    gas = np.full(len(t), float(level))
    gas[3200:k] = 15
    gas[k:] = 50
    if repeat:
        gas[k + 170 :] = 10
    carrier = np.sin(2 * np.pi * 40 * t / 1e6)
    gyro = carrier.copy()
    gyro[k : k + 250] *= 20
    gyro[k + 250 : k + 500] *= late
    gyro[k + 500 :] *= floor
    cmd = carrier * 0
    cmd[k : k + 250] = command_peak * carrier[k : k + 250]
    ranges = [(0, k + 300 if short else len(t))]
    timeline = detect(t, {}, {}, gas, ranges)
    if broken:
        t[k + 50] += 1000
    return measure(
        t,
        gyro,
        cmd,
        gas,
        ranges,
        1000,
        timeline.events,
        {k} if blocked else set(),
        0,
        lambda: False,
    )


def test_matched_burst_and_persistence():
    row = next(r for r in passage() if r.seconds == 4)
    assert row.status == "transient"
    assert row.controls >= 8 and row.background == pytest.approx(0.5, abs=0.01)
    assert row.gyro == pytest.approx((0.5, 200), abs=0.01)
    assert row.late == pytest.approx(0.5, abs=0.01)
    assert row.time_ms[[0, -1]].tolist() == [-250, 499]
    for kwargs, status in [
        ({"late": 20}, "persistent"),
        ({"late": 20, "floor": 20}, "background"),
        ({"command_peak": 15}, "pilot"),
        ({"level": 80}, "unmatched"),
        ({"short": True}, "short"),
        ({"repeat": True}, "multiple"),
    ]:
        episode = next(r for r in passage(**kwargs) if r.seconds == 4)
        assert episode.status == status


def test_rejected_windows_and_bad_clock():
    for kwargs in ({"blocked": True}, {"broken": True}):
        assert all(r.seconds != 4 for r in passage(**kwargs))
    with pytest.raises(ValueError, match="Sample rate"):
        analyze(
            None,
            {
                "capabilities": {"clock_valid": True, "mixer_throttle": True},
                "free_flight_ranges": [(0, 2000)],
                "measured_hz": 160,
            },
        )
