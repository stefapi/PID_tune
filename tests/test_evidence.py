"""F18 observations and countermeasures, independent of the desktop."""

import numpy as np
import pytest

from pid_tune.analysis.contributions import contributions
from pid_tune.analysis.evidence import evidence
from pid_tune.blackbox.settings import resolve


def observations(*, rc=None, cut=None, omit="", jitter=False):
    time = np.arange(500) * 1000
    if jitter:
        time[260] += 700
    target = np.zeros(500)
    target[20:120] = 150
    gyro = target.copy()
    gyro[20:120] -= 10
    gyro[130] = -7
    pairs = np.ones(499, dtype=bool)
    if cut is not None:
        pairs[cut] = False
    terms = {
        "P": target - gyro,
        "D": -np.diff(gyro, prepend=0),
        "I": np.where(target, 80.0, 0.0),
        "F": np.zeros(500),
    }
    terms.pop(omit, None)
    detail = contributions(time, 15, target, gyro, pairs, terms, {}, 1000, 0)
    settings = resolve({"rollPID": "42,66,21", "ff_weight": "0,30,40"}, "2025.12.x")
    session = {"parameters": settings, "fields": {}}
    return evidence(
        session,
        "roll",
        0,
        time,
        15,
        pairs,
        target - gyro,
        4.5,
        detail,
        rc,
        np.arange(500),
        terms,
    )


def test_targets_and_native_references():
    p, i, d, f, radio = observations()
    assert [a.target for a in (p, i, d, f, radio)] == ["P", "I", "D", "F", "radio"]
    assert p.parameters[0].value == 42 and p.parameters[0].source == "rollPID"
    assert p.primary.value == 4.5 and p.counterpart.value == 7
    assert p.primary.count == 499
    assert i.primary.value == 0 and i.counterpart.value == 80
    assert "unknown_i_limit" in i.limits
    assert d.primary.value == 140 and d.context[1].value == 7
    assert d.counterpart.count == d.counterpart.eligible == 2
    assert d.counterpart.ranges.tolist() == [[15, 265], [265, 515]]
    assert f.primary.value == 0 and f.counterpart.value == 5
    assert f.primary.ranges.tolist() == [[34, 36]]
    assert f.parameters[0].state == "zero" and "ff_disabled" in f.limits
    assert "term_zero" in f.limits
    assert not radio.paired and "missing_rc" in radio.limits


def test_unavailable_signals_do_not_erase_other_observations():
    f = observations(omit="F")[3]
    assert f.primary.count == 0 and f.primary.eligible == 1 and f.primary.value is None
    assert "term_absent" in f.limits and f.counterpart.value == 5
    d = observations(omit="D")[2]
    assert not d.paired and d.context[1].value == 7
    d = observations(jitter=True)[2]
    assert d.counterpart.eligible == 2 and d.counterpart.ranges.tolist() == [[15, 265]]
    assert "partial_cases" in d.limits
    i = observations(cut=150)[1]
    assert (
        i.primary.count == 1
        and not i.counterpart.count
        and "no_counterpart" in i.limits
    )


def test_radio_intervals_exclude_gaps_and_select_nearest():
    rc = np.zeros(500)
    rc[5:10] = 1
    rc[30:50] = 2
    radio = observations(rc=rc, cut=15)[-1]
    m = radio.primary
    assert m.count == 2 and m.eligible == 3
    assert m.value == pytest.approx(19.25) and m.nearest == 1
    assert m.ranges.tolist() == [[19, 26], [44, 66]]
    assert radio.context[0].value == 12.5
    assert radio.context[1].value == 0
    assert radio.counterpart.count == 498
    assert {"rc_cuts", "rc_not_packets", "missing_rxSignalReceived"} <= set(
        radio.limits
    )
    rc[40] = np.nan
    radio = observations(rc=rc, cut=15)[-1]
    assert radio.primary.count == 1 and radio.counterpart.count == 496
    assert radio.primary.value == 5


def test_constant_command_is_not_a_measured_interval():
    radio = observations(rc=np.zeros(500))[-1]
    assert radio.primary.value is None and radio.counterpart.value is not None
    assert "constant_rc" in radio.limits
