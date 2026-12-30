"""Guards and paired statistics for the guided comparison."""

import os
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from pid_tune.analysis import before_after as ab


def test_paired_medians_keep_the_same_support():
    a = ab.Sample(ab.GRID, 2, 70, 6, 3)
    b = ab.Sample(-ab.GRID, 4, 50, 5, 4)
    r = ab.aggregate(
        [(a, b), (replace(a, settled=None, rebound=6), replace(b, noise=None))]
    )
    assert r.count == 2
    assert r.metrics == ((4, 4), (None, None), (6, 5), (None, None))
    np.testing.assert_array_equal(r.curves[0], ab.GRID)
    with pytest.raises(ValueError, match="No comparable stop"):
        ab.aggregate([])


@pytest.mark.parametrize(
    ("keys", "uids", "confirmed", "message"),
    [
        (("a", "a"), ("m", "m"), True, "separate"),
        (("a", "b"), ("m", "n"), True, "Different profiles"),
        (("a", "b"), (None, "m"), False, "Confirm"),
    ],
)
def test_machine_guard_before_reading_traces(
    monkeypatch, keys, uids, confirmed, message
):
    flights = [SimpleNamespace(key=k, uid=u) for k, u in zip(keys, uids, strict=True)]
    monkeypatch.setattr(ab, "live_flights", lambda cache, sessions: flights)
    with pytest.raises(ValueError, match=message):
        ab.compare(None, [], "roll", confirmed)


def test_trends_intersect_active_stops_and_keep_missing_metrics(monkeypatch):
    from pid_tune.analysis import trends as t

    sessions = [{"sha256": k, "offset": 0} for k in "abc"]
    flights = [SimpleNamespace(key=(k, 0), uid="same") for k in "abc"]
    monkeypatch.setattr(t, "live_flights", lambda *_: flights)
    monkeypatch.setattr(
        t, "load", lambda _, s, c: SimpleNamespace(reason="", name=s["sha256"])
    )
    edges = {"b": [(0, 1, 1), (1, 2, 1), (2, 2, 2)], "c": [(0, 2, 3), (1, 3, 1)]}
    monkeypatch.setattr(t, "ranked_edges", lambda _, a, b, *args: edges[b.name])
    stops = {
        i: ab.Sample(ab.GRID, i, None if i == 1 else 30, 5, None if i == 3 else 3)
        for i in [1, 2, 3]
    }
    monkeypatch.setattr(t, "samples", lambda *_, **kwargs: stops)
    full, common = t.trends(None, sessions, "roll", ("a", 0))
    assert all(r.count == 3 and r.metrics == (2, None, 5, None) for r in full.values())
    assert all(r.count == 1 for r in common.values())
    assert common["a", 0].metrics == (2, 30, 5, 3)
    assert common["b", 0].metrics == (2, 30, 5, 3)
    assert common["c", 0].metrics == (3, 30, 5, None)
    edges["b"] = []
    _, common = t.trends(None, sessions, "roll", ("a", 0))
    assert all(not r.count and r.metrics == (None,) * 4 for r in common.values())
    with pytest.raises(InterruptedError):
        t.trends(None, sessions, "roll", ("a", 0), lambda: True)
    flights[1].uid = None
    with pytest.raises(ValueError, match="profil"):
        t.trends(None, sessions, "roll", ("a", 0))


def test_asymmetries_use_paired_differences():
    from pid_tune.analysis.asymmetry import Directions

    a = ab.Sample(ab.GRID, 1, 50, 6, 2)
    pairs = [
        (replace(a, rebound=x), replace(a, rebound=y))
        for x, y in [(1, 9), (3, 2), (11, 10)]
    ]
    pairs[0] = (replace(pairs[0][0], settled=None), pairs[0][1])
    d = Directions(3, 3, ab.aggregate(pairs))
    assert d.result.metrics[0] == (3, 9)
    assert d.differences() == (1, None, 0, 0)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="requires local logs")
def test_aos_ranking_changes_with_goal_but_keeps_motor_warning(tmp_path):
    from contextlib import closing
    from pathlib import Path

    from pid_tune.advisor.ranking import rank
    from pid_tune.analysis.trends import trends
    from pid_tune.importer import Library
    from pid_tune.storage import profiles

    root = Path(__file__).resolve().parents[1] / "data/blackbox/chirp"
    sessions = []
    with closing(Library(tmp_path)) as library:
        for name in ("20250907_aosmini_00.bbl", "20250918_aosmini_01.bbl"):
            log = library.import_file(root / name)
            sessions.append(
                log["sessions"][0] | {"file": name, "sha256": log["sha256"]}
            )
    profiles.register(tmp_path, sessions)
    profile = profiles.save(tmp_path, profiles.Hardware("AOS Mini"))
    for flight in profiles.live_flights(tmp_path, sessions):
        profiles.associate(tmp_path, flight, profile)
    flights = profiles.live_flights(tmp_path, sessions)
    active = flights[0].key
    _, paired = trends(tmp_path, sessions, "pitch", active)
    assert paired[active].count == 4
    freestyle = rank(flights, active, paired, "freestyle")
    cinema = rank(flights, active, paired, "cinematic")
    assert freestyle[0].keys == (active,)
    assert cinema[0].keys == (flights[1].key,)
    assert all(
        r.status == "saturation" and r.bounds is None for r in freestyle + cinema
    )

    # A same-settings repeat must not count as a second experimental configuration.
    from pid_tune.advisor.ranking import explain

    with closing(Library(tmp_path)) as library:
        name = "20250918_aosmini_00.bbl"
        log = library.import_file(root / name)
        other = log["sessions"][0] | {"file": name, "sha256": log["sha256"]}
    profiles.register(tmp_path, [other])
    profiles.associate(tmp_path, profiles.live_flights(tmp_path, [other])[0], profile)
    sessions.append(other)
    flights = profiles.live_flights(tmp_path, sessions)
    _, paired = trends(tmp_path, sessions, "pitch", active)
    assert paired[active].count == 2
    for goal, expected, d_points in (
        ("freestyle", -16.29, 6.404),
        ("cinematic", 12.46, 25.614),
    ):
        groups = rank(flights, active, paired, goal)
        details = explain(groups, active, paired, goal, flights[1].key)
        assert details.score == expected
        assert details.points[3] == pytest.approx(d_points, abs=0.001)
        assert all(p < 0 for p in details.points[:3])
        assert details.repeats == 1 and not any(details.limits)
        assert all(g.status == "saturation" for g in groups)
