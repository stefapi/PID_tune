"""Control-only matching, strict boundaries and independent session identities."""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from pid_tune.analysis import witnesses as w
from pid_tune.storage.annotations import Identity, Review, save

A = w.Stop(
    ("abc", 0),
    Identity("v1", "stop", "pitch", 300000, 300, 1),
    (0, 800),
    500,
    90,
    30,
    "held",
    False,
    False,
    True,
)
B = replace(
    A, identity=replace(A.identity, at_us=1100000, anchor=1100), view=(800, 1600)
)


@pytest.mark.parametrize("strict,scale", [(False, 1), (True, 0.5)])
def test_limits_symmetric(strict, scale):
    b = replace(
        B,
        peak=500 - 100 * scale,
        duration_ms=90 + 30 * scale,
        gas_mean=30 + 10 * scale,
        plateau=True,
    )
    assert w.compare(A, b, strict=strict).eligible
    assert w.compare(b, A, strict=strict).eligible
    failed = replace(
        b,
        peak=b.peak - 0.01,
        duration_ms=b.duration_ms + 0.01,
        gas_mean=b.gas_mean + 0.01,
    )
    for first, second in ((A, failed), (failed, A)):
        assert w.compare(first, second, strict=strict).refusals == (
            "peak",
            "duration",
            "gas",
        )


def test_identity_overlap_and_machine():
    assert w.compare(A, A).refusals == ("self",)
    assert w.compare(A, replace(B, view=(799, 1599))).refusals == ("overlap",)
    other = replace(A, source=("abc", 1))
    assert w.compare(A, other).refusals == ("machine",)
    assert w.compare(A, other, confirmed=True).eligible
    local = w.Pool({"sha256": "abc", "offset": 0}, (A, B))
    remote = w.Pool({"sha256": "abc", "offset": 1}, (other,))
    results = list(w.search(A, [remote, local, local], confirmed=[other.source]))
    assert [r.candidate for r in results if r.eligible] == [B, other]
    invalid = replace(
        B,
        identity=replace(B.identity, direction=-1, axis="yaw"),
        blocked=True,
        gas_state="low",
    )
    assert w.compare(A, invalid).refusals == ("excluded", "axis", "direction", "regime")
    assert w.compare(A, replace(B, gas_mean=None)).refusals == ("unknown_gas",)
    assert "short" in w.compare(A, replace(B, complete_input=False)).refusals


@pytest.mark.parametrize("rate", [1000, 2000, 4000])
def test_commands_only_and_exclusion(tmp_path, monkeypatch, rate):
    t = np.arange(0, 2200000, 1000000 // rate)
    x = np.zeros_like(t)
    x[(t >= 200000) & (t < 300000)] = 500
    x[(t >= 1200000) & (t < 1300000)] = 500
    values = {
        "setpoint[0]": x,
        "setpoint[3]": np.full(len(t), 25.0),
        "gyroADC[0]": x.copy(),
    }

    def traces(path, session, names):
        assert all(k.startswith("setpoint[") for k in names)
        return SimpleNamespace(
            time=t,
            channels={"setpoint[0]": SimpleNamespace(unit="deg/s")},
            values={k: values[k] for k in names if k in values},
        )

    monkeypatch.setattr(w, "Traces", traces)
    s = {
        "arrow": "flight",
        "sha256": "abc",
        "offset": 0,
        "free_flight_ranges": [(0, len(t))],
        "capabilities": {"clock_valid": True, "mixer_throttle": True},
    }
    pool = w.load(tmp_path, s)
    a, b = pool.stops
    assert w.compare(a, b).eligible and a.gas_mean == 25
    values["gyroADC[0]"] = -x * 5
    values["setpoint[3]"][t > 1300000] = 90
    assert w.load(tmp_path, s).stops == pool.stops
    save(tmp_path, s, b.identity, 0, Review("wrong", "Faux positif"))
    after = w.load(tmp_path, s)
    assert w.compare(*after.stops).refusals == ("excluded",)
    values["setpoint[3]"][t == 250000] = np.nan
    assert w.load(tmp_path, s).stops[0].gas_mean is None
    s["free_flight_ranges"] = [(rate // 5, len(t))]
    assert not w.load(tmp_path, s).stops[0].complete_input
    with pytest.raises(InterruptedError):
        w.load(tmp_path, s, lambda: True)
