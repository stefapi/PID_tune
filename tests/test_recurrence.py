"""Exploratory repeatability is not a new calibration."""

from dataclasses import replace

import pytest

from pid_tune.advisor import recurrence as r
from pid_tune.storage.profiles import Flight, Hardware

TRIAL = r.Trial(
    120, 115, 115, 117, "Hz", "noise", ("roll", "pitch", "yaw"), "unchanged"
)
ACTIVE = r.Reading(("a", 0), "A", "", {"filter": TRIAL})


def test_per_file_consensus_includes_missing_and_disagreeing_sessions():
    rows = [
        r.Reading(("b", 0), "B1", "", {"filter": replace(TRIAL, peak="axis_changed")}),
        r.Reading(("b", 1), "B2", "", {"filter": TRIAL}),
        r.Reading(("c", 0), "C1", "", {"filter": TRIAL}),
        r.Reading(("c", 1), "C2", "", {}),
        r.Reading(("d", 0), "D", "settings", {}),
    ]
    assert r.Review(ACTIVE, rows).support("filter") == (1, 2)
    assert r.Review(ACTIVE, []).support("filter") == (0, 0)


@pytest.mark.parametrize(
    "change",
    [
        {"peak": "untested"},
        {"peak": "changed"},
        {"peak": "absent"},
        {"current": 119},
        {"upper": 118},
        {"value": 116},
        {"unit": "%"},
        {"reason": "other"},
        {"axes": ("roll",)},
    ],
)
def test_match_requires_same_stable_trial_on_both_sides(change):
    other = replace(TRIAL, **change)
    assert not TRIAL.matches(other)
    assert not other.matches(TRIAL)


def flight(sha):
    log = {
        "family": "2025.12.x",
        "firmware": "BF",
        "board": "FC",
        "nominal_hz": 2000,
        "capabilities": {"clock_valid": True},
        "free_flight_ranges": [[0, 5000]],
        "parameters": {"rollPID": {"value": [42, 65, 21]}},
        "file": sha,
        "index": 1,
    }
    return Flight((sha, 0), log, "uid", Hardware("Mini"), None, 1)


def test_comparison_requires_same_profile_settings_and_valid_acro():
    a, b = flight("a"), flight("b")
    assert not r.exclusion(a, b)
    assert r.exclusion(a, replace(a, key=("a", 100))) == "same_file"
    assert r.exclusion(a, replace(b, uid="other")) == "hardware"
    assert (
        r.exclusion(a, replace(b, snapshot=Hardware("Mini", mass_g=300))) == "hardware"
    )
    assert r.exclusion(a, replace(b, correction=14)) == "hardware"
    for issue, diff in [
        ("firmware", {"board": "other"}),
        ("firmware", {"nominal_hz": 1000}),
        ("clock", {"capabilities": {"clock_valid": False}}),
        ("acro", {"free_flight_ranges": []}),
        ("settings", {"parameters": {"rollPID": {"value": [41, 65, 21]}}}),
    ]:
        assert r.exclusion(a, replace(b, log=b.log | diff)) == issue


def test_cancellation_before_analyzing(monkeypatch):
    monkeypatch.setattr(r, "live_flights", lambda *_: [flight("a"), flight("b")])
    with pytest.raises(InterruptedError):
        r.review(None, [], ("a", 0), cancelled=lambda: True)
