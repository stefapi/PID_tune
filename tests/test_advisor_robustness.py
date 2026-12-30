from copy import deepcopy

import numpy as np
import pytest

from pid_tune.advisor.robustness import candidate, evaluate
from pid_tune.desktop.robustness import trial_note


def test_peak_clips_at_missing_samples_and_range_boundaries():
    time = np.arange(20) * 50_000
    signal = np.ones(20)
    signal[[0, 19]] = 100
    signal[7] = np.nan
    signal[9] = -10
    ranges = [[2, 10], [10, 18]]
    peak = candidate(time, signal, ranges)
    assert (peak["first"], peak["anchor"], peak["stop"]) == (8, 9, 10)
    assert peak["energy_pct"] == pytest.approx(10100 / 114)
    assert peak["remaining"] == 13
    assert peak["outside_rms"] == 1
    assert candidate(time, np.zeros(20), ranges) is None


def plan(**values):
    return {
        "gains": {
            "rows": [
                {
                    "hypothesis": {
                        "parameter": key,
                        "value": n,
                        "evidence": {"axis": axis},
                    }
                }
                for key, (n, axis) in values.items()
            ]
        },
        "filters": {"stages": []},
        "advanced": {},
        "synthesis": {"proposals": {}},
        "checks": {"pid.stop/roll": {"status": "review", "blocked_by": []}},
    }


SESSION = {"free_flight_ranges": [[10, 510], [550, 1050]], "measured_hz": 500}
PEAK = {"first": 100, "stop": 200, "frames": 1000, "remaining": 900, "energy_pct": 50}


def test_only_original_trials_survive_and_blockers_are_compared():
    before = plan(P=(12, "roll"), I=(20, "roll"), D=(16, "roll"), LPF=(200, "pitch"))
    original = deepcopy(before)

    def replay(trimmed):
        assert trimmed["free_flight_ranges"] == [[10, 100], [200, 510], [550, 1050]]
        assert trimmed["free_flight_frames"] == 900
        after = plan(P=(12, "roll"), I=(21, "roll"), FF=(50, "roll"), LPF=(200, "roll"))
        after["checks"]["pid.stop/roll"]["blocked_by"] = ["motors.low/roll"]
        return after

    result = evaluate(SESSION, before, PEAK, replay)
    assert before == original
    assert result["targets"] == {
        "P": "unchanged",
        "I": "changed",
        "D": "absent",
        "LPF": "axis_changed",
    }
    assert result["checks"]["pid.stop/roll"]["blocked_by"] == ["motors.low/roll"]
    assert "another flight" in trial_note({"robustness": result}, "D")
    assert "another flight" in trial_note({"robustness": result}, "I")


def test_support_limits_and_cancellation():
    def cancel(_):
        raise InterruptedError

    assert (
        evaluate(SESSION, plan(), dict(PEAK, energy_pct=49), cancel)["status"]
        == "not_needed"
    )
    for session, peak in [
        (SESSION, dict(PEAK, remaining=899)),
        (dict(SESSION, measured_hz=901), PEAK),
    ]:
        result = evaluate(session, plan(P=(12, "roll")), peak, cancel)
        assert result["status"] == "short" and result["targets"] == {"P": "untested"}
    with pytest.raises(InterruptedError):
        evaluate(SESSION, plan(), PEAK, cancel)
