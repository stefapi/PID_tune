from dataclasses import replace

import numpy as np
import pytest

from pid_tune.analysis.paired_stops import Pair, Side, align
from pid_tune.analysis.stop_response import measure
from pid_tune.analysis.witness_ranking import rank
from pid_tune.analysis.witnesses import Inputs, Pool, Stop
from pid_tune.storage.annotations import (
    Identity,
    exclude_pair,
    history,
    pair_exclusions,
)


def side(name, step=1000, command=300000, base=50):
    time = np.arange(-150000, 350000, step)
    anchor = int(time.searchsorted(0))
    target = np.where(time >= command, -120.0, 0.0)
    gyro = np.where(
        time >= command, -500.0, np.where(time >= 100000, -100.0, float(base))
    )
    signal = np.where(time >= 100000, 0.0, 50.0)
    r = measure(time, target, gyro, {"motorPercent[0]": signal}, anchor, 1)
    key = Identity("acro-events-v1", "stop", "pitch", 0, anchor, 1)
    inputs = Inputs(((0.0,) * 151,) * 4)
    stop = Stop(
        (name, 0), key, (0, len(time)), 500, 100, 25, "held", False, False, True, inputs
    )
    return Side(stop, name, 0, r, r.end, r.duration_ms)


def test_native_rates_cut_and_reverse():
    a, b = side("a", 500, 70000), side("b", 1000, base=80)
    assert b.response.contacts and b.response.rebound
    p = align(a, b)
    assert p.a.response.end == "command" and p.b.response.end == "common"
    assert p.a.duration_ms == 70 and p.b.duration_ms == 250
    for s, rms, n in [(p.a, 50, 141), (p.b, 80, 71)]:
        r = s.response
        assert r.duration_ms == 70 and r.rms == pytest.approx(rms)
        assert r.trace.end_target == 0 and r.trace.end_gyro == rms
        assert r.maximum_deg == pytest.approx(rms * 0.07)
        assert len(r.trace.integral) == n
        assert not r.rebound and not r.contacts and r.margin == 50
    assert next(m for m in p.metrics if m.key == "rms").delta == pytest.approx(30)
    assert next(m for m in p.metrics if m.key == "settled_ms").delta is None
    assert p.swapped().metrics == align(b, a).metrics
    for left, right in zip(p.metrics, p.swapped().metrics, strict=True):
        if left.delta is not None:
            assert right.delta == -left.delta


def test_between_samples_excludes_next_command():
    pair = align(side("a", 500, 69500), side("b", 1000, 70000))
    assert pair.b.response.trace.observed_ms[-1] == 69.5
    assert pair.b.response.rms == pytest.approx(50)
    assert pair.b.response.trace.end_gyro == 50
    assert pair.b.response.trace.end_target == 0


def test_incompatible_and_manual():
    a, b = side("a"), side("b", command=70000)
    assert all(row.delta is None for row in Pair(a, b).metrics)
    other = replace(
        b, stop=replace(b.stop, identity=replace(b.stop.identity, axis="roll"))
    )
    manual = align(a, other, ("axis",))
    assert all(row.delta is None for row in manual.metrics)
    assert align(a, b, ("gas",)).refusals == ("gas",)
    with pytest.raises(ValueError):
        align(a, a)
    with pytest.raises(ValueError):
        align(a, b, ("machine",))
    with pytest.raises(ValueError):
        align(a, replace(b, stop=replace(b.stop, blocked=True)))


def test_persistent_symmetric_pair_exclusion(tmp_path):
    a, b, c = (side(key).stop for key in "abc")
    pools = [Pool({"sha256": s.source[0], "offset": 0}, (s,)) for s in (a, b, c)]

    def candidates(origin):
        result = rank(
            origin,
            pools,
            confirmed=[s.source for s in (a, b, c)],
            excluded=pair_exclusions(tmp_path, origin),
        )
        return {m.comparison.candidate.source for m in result.matches}

    assert candidates(a) == {b.source, c.source}
    exclude_pair(tmp_path, a, b, True)
    assert candidates(a) == {c.source}
    assert candidates(b) == {c.source}
    assert candidates(c) == {a.source, b.source}
    assert not history(tmp_path, pools[0].session)
    exclude_pair(tmp_path, b, a, False)
    assert candidates(a) == {b.source, c.source}
