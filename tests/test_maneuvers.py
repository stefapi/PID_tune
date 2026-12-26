"""T12/T27. Candidate timing, group influence and independent historical mask."""

from dataclasses import replace

import numpy as np
import pytest

from pid_tune.analysis.maneuvers import detect, influence
from pid_tune.analysis.response import welch


def analyze(x, y=None, cuts=(), context=False, cancelled=lambda: False):
    if y is None:
        y = x.copy()
    t = np.arange(len(x)) * 500
    pairs = np.ones(len(x) - 1, bool)
    for cut in cuts:
        pairs[cut - 1] = False
    spectrum = welch(t, x, y, pairs, 2000, first=41)
    margin = np.full(len(x), 15.0)
    margin[650] = 0.0
    items = detect(
        t,
        x,
        y,
        pairs,
        41,
        spectrum,
        {"pitch": x / 4} if context else {},
        np.full(len(x), 50.0) if context else None,
        margin if context else None,
        [np.full(len(x), 200.0)] if context else [],
        cancelled,
    )
    return items, spectrum


def test_transitions_overlap_and_saturation():
    x = np.zeros(2000)
    x[600:800] = 200
    x[800:1000] = -240
    y = x.copy()
    y[1000:1010] = -50
    y[1010:1020] = 28
    y[1020:1030] = -12
    (attack, reverse, stop), s = analyze(x, y, context=True)
    assert [attack.kind, reverse.kind, stop.kind] == ["attack", "reverse", "stop"]
    assert attack.first == 41 + 600 - 256 and attack.anchor == 641
    assert attack.group == reverse.group == stop.group
    assert attack.margin == 0 and stop.margin == 15
    assert attack.throttle == 50 and attack.gas_band == 1 and attack.rpm == 12000
    assert dict(attack.secondary) == {"pitch": 60}
    assert reverse.command == -240 and stop.command == -240
    assert stop.rebound == 28 and stop.crossings == 2 and attack.rebound is None
    r = influence([attack, reverse, stop], s)
    assert len(r.groups) == 1 and not r.accepted.any() and np.isnan(r.coherence).all()


def test_no_crossing_and_no_gyro_trigger():
    x = np.zeros(2400)
    y = x.copy()
    y[1000:1100] = 300
    assert not analyze(x, y)[0]
    x[600:610] = 300
    assert not analyze(x)[0]
    x[600:1100] = 300
    x[1100:1170] = 0
    x[1170:] = 300
    items, _ = analyze(x, cuts=(600,))
    assert not items
    items, _ = analyze(x, cuts=(650,))
    assert len(items) == 1 and items[0].stop == 691
    assert items[0].x is None and items[0].margin is None
    assert items[0].rpm is None and items[0].gas_band == -1
    with pytest.raises(InterruptedError):
        analyze(x, cancelled=lambda: True)


def test_group_weighting_delay_and_historical_votes():
    x = np.zeros(12000)
    for i in range(500, 12000, 2000):
        x[i : i + 800] = 200
    y = np.r_[np.zeros(6), x[:-6]]
    items, s = analyze(x, y)
    events = [e for e in items if e.kind == "attack"]
    assert len(events) == 6
    base = influence(events, s)
    assert len(base.groups) == 6 and base.accepted.all()
    np.testing.assert_allclose(base.effective, 6)
    np.testing.assert_allclose(base.shares, 1 / 6)
    np.testing.assert_allclose(base.deviation, 0, atol=1e-12)
    np.testing.assert_allclose(base.delay_ms[4:-2], 3, atol=0.2)
    np.testing.assert_array_equal(base.votes, s.votes[2:42:2])
    np.testing.assert_array_equal(base.historical, s.accepted[2:42:2])
    duplicate = influence([*events, events[0]], s)
    np.testing.assert_allclose(base.shares, duplicate.shares)
    dominant = replace(events[0], x=events[0].x * 5, y=events[0].y * 5)
    result = influence([dominant, *events[1:]], s)
    assert np.all(result.shares[0] > 0.8) and np.all(result.coherence > 0.99)
    assert not result.accepted.any() and np.isnan(result.delay_ms).all()
    changed = replace(events[0], y=events[0].y * 2.5)
    result = influence([changed, *events[1:]], s)
    assert np.all(result.deviation > 0.15) and not result.accepted.any()
    assert influence(events[1:], s).accepted.all()
    assert influence([], s) is None


def test_one_dominant_transition_despite_four_agreeing_quarters():
    x = np.zeros(32000)
    for k in range(4):
        x[k * 8000 + 3000 : k * 8000 + 4000] = 900 if k == 1 else 120
    events, s = analyze(x)
    attacks = [e for e in events if e.kind == "attack"]
    result = influence(attacks, s)
    assert np.all(result.reasons == "dominant")
    assert result.historical.sum() == 18 and result.votes[0] == 4
    assert result.effective[0] == pytest.approx(1.10846, abs=1e-5)
    assert np.all(result.shares[1] > 0.94)
    assert influence([e for e in attacks if e.command < 300], s).accepted.all()
