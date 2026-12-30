"""Reviewed Betaflight builds, native headers and separate ANGLE measurements."""

import os
from contextlib import closing
from pathlib import Path

import pyarrow as pa
import pytest

from pid_tune import advisor
from pid_tune.analysis.chain import chain
from pid_tune.analysis.configuration import settings
from pid_tune.analysis.explorer import Traces
from pid_tune.analysis.timeline import timeline
from pid_tune.blackbox.decode import physical
from pid_tune.blackbox.headers import Session, parameters, sessions
from pid_tune.importer import Library

DATA = Path(__file__).resolve().parents[1] / "data/blackbox"
V43 = "Betaflight 4.3.1 (8d4f005) STM32F405"
V45 = "Betaflight 4.5.1 (77d01ba3b) STM32F405"


def header(revision, **extra):
    return Session(0, 0, {"Firmware revision": revision, **extra}, 0)


@pytest.mark.parametrize(
    "revision",
    [
        "Betaflight 4.3.1",
        "Betaflight 4.3.1 (77d01ba3b)",
        "Betaflight 4.5.2 (77d01ba3b)",
        "Betaflight 4.5.1 (other)",
    ],
)
def test_unreviewed_builds_remain_raw(revision):
    h = header(revision, blackbox_high_resolution="0")
    assert h.family == "unknown"
    b = physical(pa.record_batch({"setpoint[3]": [234]}), h)
    assert b.field(0).metadata[b"unit"] == b"raw"


def test_resolution_and_throttle_are_independent():
    for revision, options, unit, expected in (
        (V43, {}, "deg/s", 120),
        (V43, {"blackbox_high_resolution": "1"}, "raw", 120),
        (V45, {}, "raw", 120),
        (V45, {"blackbox_high_resolution": "0"}, "deg/s", 120),
        (V45, {"blackbox_high_resolution": "1"}, "deg/s", 12),
    ):
        h = header(revision, **options)
        b = physical(
            pa.record_batch(
                {"gyroADC[0]": [120], "setpoint[1]": [120], "setpoint[3]": [560]}
            ),
            h,
        )
        assert b.column(0)[0].as_py() == b.column(1)[0].as_py() == expected
        assert b.field(0).metadata[b"unit"].decode() == unit
        assert b.column(2)[0].as_py() == 56


def test_native_coefficients_and_effective_d():
    s = next(sessions(DATA / "btfl_001.bbl"))
    p = parameters(s)
    assert p["rollPID"]["raw"] == "45,80,40"
    assert p["rollPID"]["value"] == {"P": 45, "I": 80, "D": 30}
    assert p["d_max"]["value"] == {"roll": 40, "pitch": 46, "yaw": 0}
    assert p["d_min"]["value"] == {"roll": 30, "pitch": 34, "yaw": 0}
    assert p["rc_smoothing_active_cutoffs_ff_sp_thr"]["value"] == {
        "setpoint": 25,
        "throttle": 187,
    }
    log = {"firmware": V45, "family": s.family, "parameters": p}
    differences = {d.key: d for d in settings(log, log)}
    assert differences["rollPID.D"].a.value == 30
    assert differences["d_max.roll"].a.value == 40
    assert (
        differences["rc_smoothing_active_cutoffs_ff_sp_thr.throttle"].status == "same"
    )
    p["rollPID"]["raw"] = "51,80,43"
    changed = {d.key: d for d in settings(log, log)}
    assert changed["rollPID.D"].a.state == "invalid"
    assert changed["d_max.roll"].a.state == "invalid"
    for extra in ({"d_min": "bad"}, {"d_max": "32,42,0"}):
        invalid = parameters(header(V45, **(s.headers | extra)))
        assert invalid["rollPID"]["value"] is None
        assert invalid["d_max"]["value"] is None


@pytest.mark.parametrize("revision", [V43, V45])
def test_mode_mask_rx_and_angle_summary(revision):
    s = header(
        revision,
        blackbox_high_resolution="0",
        debug_mode="97",
        **{"I interval": "8", "P interval": "1"},
    )
    flags = [None, 1, 3, 3, 3, 65, 129, 1, 1, 1]
    n = len(flags)
    data = pa.table(
        {
            "time": [1000 * i for i in range(n)],
            "loopIteration": range(n),
            "flightModeFlags": flags,
            "failsafePhase": [0] * n,
            "rxFlightChannelsValid": [1] * n,
            "rxSignalReceived": [1] * 4 + [0] + [1] * 5,
            "debug[0]": [1] * n,
            "setpoint[0]": [10] * n,
            "gyroADC[0]": [0, 0, 7, 6, 100, 0, 0, 0, 0, 0],
        }
    )
    for size in (1, 3, 10):
        result = timeline(pa.Table.from_batches(data.to_batches(max_chunksize=size)), s)
        assert result["free_flight_ranges"] == [[1, 2], [7, 10]]
        assert result["angle_ranges"] == [[2, 4]]
        assert result["angle_tracking"]["rms_dps"] == {
            "roll": 3.536,
            "pitch": None,
            "yaw": None,
        }
        assert not result["chirp_supported_by_family"] and result["chirp"] is None
        assert not any(seg["chirp_requested"] for seg in result["flight_segments"])
    assert not timeline(data.drop(["rxSignalReceived"]), s)["free_flight_ranges"]


def test_slider_comparison_and_fixed_d():
    def log(name):
        s = next(sessions(DATA / name))
        return {
            "parameters": parameters(s),
            "family": s.family,
            "firmware": s.headers["Firmware revision"],
        }

    a, b = log("pd_06.bbl"), log("pd_16.bbl")
    assert a["parameters"]["d_max"]["value"]["roll"] == 0
    assert a["parameters"]["rollPID"]["value"]["D"] == 17
    changes = {r.key: r for r in settings(a, b) if r.status == "changed"}
    assert changes["simplified_d_gain"].delta == 100
    assert changes["rollPID.D"].delta == 30
    assert "rollPID.P" not in changes and "rollPID.I" not in changes


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="Real flights")
def test_all_4x_sessions(tmp_path):
    files = [
        "4s",
        "btfl_001",
        "ff_0",
        "ff_05",
        "ff_10",
        "i_06",
        "i_09",
        "i_12",
        "m_1",
        "m_12",
        "m_14",
        "m_16",
        "m_18",
        "pd_06",
        "pd_08",
        "pd_10",
        "pd_12",
        "pd_14",
        "pd_16",
    ]
    frames = acro = angle = total = 0
    with closing(Library(tmp_path)) as library:
        for name in files:
            f = library.import_file(DATA / (name + ".bbl"))
            assert len(f["sessions"]) == (2 if name == "i_09" else 1)
            for raw in f["sessions"]:
                s = dict(raw, sha256=f["sha256"], file=f["file"])
                assert s["family"] == ("4.5.x" if name == "btfl_001" else "4.3.x")
                assert s["warnings"] == ["incomplete_arming"]
                assert all(a["tracking"] for a in s["capabilities"]["axes"].values())
                assert s["capabilities"]["mixer_throttle"]
                assert chain(s).layout.family == s["family"]
                assert not any(
                    p["state"] in {"invalid", "ambiguous"}
                    for p in s["parameters"].values()
                )
                total += 1
                frames += s["frames"]
                acro += bool(s["free_flight_ranges"])
                angle += bool(s.get("angle_tracking"))
                assert not s["chirp"]
                rep, _ = advisor.inspect_session(library.cache.path, s)
                assert rep["firmware_scope"] == s["family"]
                plan = rep["plan"]
                assert not plan["synthesis"]["proposals"]
                if not s["free_flight_ranges"]:
                    assert s["angle_tracking"]["frames"] > 10000
                    assert plan["filters"]["reason"] == "no_free_flight"
                    assert not plan["effort"]
                    assert not any(r.get("hypothesis") for r in plan["gains"]["rows"])
                    continue
                assert (
                    rep["context"]["roll"]["gains"]["readings"]["error_rms"]["count"]
                    > 0
                )
                assert plan["filters"]["reason"] is None
                assert set(plan["effort"]) == {"roll", "pitch", "yaw"}
                test = plan["robustness"]
                assert all(x == "unchanged" for x in test["targets"].values())
                if name == "i_09":
                    assert not test["targets"]
                    if s["index"] == 1:
                        assert test["status"] == "replayed"
                        peak = test["peak"]
                        assert (peak["axis"], peak["signal"]) == ("roll", "error")
                        assert peak["energy_pct"] == pytest.approx(91.65, abs=0.01)
                        assert peak["outside_rms"] == pytest.approx(7.46, abs=0.01)
                    else:
                        assert test["status"] == "not_needed"
                if name == "ff_0":
                    review = plan["effort"]["roll"]
                    assert review["focus"] == "delay"
                    assert review["timing"]["lag_ms"] == pytest.approx(16, abs=0.01)
                    assert review["timing"]["residual"] == pytest.approx(4.17, abs=0.01)
                    assert plan["effort"]["yaw"]["focus"] == "weak"
                if name in ("btfl_001", "ff_10"):
                    traces = Traces(
                        library.cache.path / s["arrow"],
                        s,
                        ["setpoint[0]", "gyroADC[0]", "setpoint[3]", "motorHz[0]"],
                    )
                    values = traces.values
                    if name == "btfl_001":
                        assert s["free_flight_ranges"] == [[1, 38344]]
                        assert s["angle_ranges"][0][0] >= 38344
                        assert values["motorHz[0]"][3072] == pytest.approx(25100 / 420)
                        assert values["setpoint[3]"][3072] == pytest.approx(49.8)
                        assert s["capabilities"]["axes"]["roll"]["gyro_pair"]
                    else:
                        assert values["setpoint[0]"][3072] == 162
                        assert values["gyroADC[0]"][3072] == 155
                        assert values["setpoint[3]"][3072] == pytest.approx(24.2)
                        assert "motorHz[0]" not in values
    assert (total, frames, acro, angle) == (20, 474061, 8, 13)


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="Real flights")
def test_effort_selection_excludes_angle_and_anchors_proof(tmp_path):
    from pid_tune.analysis.navigation import Selection

    with closing(Library(tmp_path)) as library:
        f = library.import_file(DATA / "btfl_001.bbl")
        s = dict(f["sessions"][0], sha256=f["sha256"], file=f["file"])
        cache = library.cache.path
        rep, _ = advisor.inspect_session(cache, s, frames=(1000, 18000))
        review = rep["plan"]["effort"]["roll"]
        assert 0 < review["frames"] <= 17000
        traces = Traces(cache / s["arrow"], s, ["setpoint[3]"])
        ref = Selection.decode(review["reference"], traces)
        a, b = traces.interval(ref.start, ref.end)
        assert 1000 <= a < b <= 18000
        assert min(traces.values["setpoint[3]"][a:b]) >= 15
        peak = rep["plan"]["robustness"]["peak"]
        ref = Selection.decode(peak["reference"], traces)
        assert traces.interval(ref.start, ref.end) == (peak["first"], peak["stop"])
        assert 1000 <= peak["first"] <= peak["anchor"] < peak["stop"] <= 18000
        rep, _ = advisor.inspect_session(cache, s, frames=tuple(s["angle_ranges"][0]))
        assert not rep["plan"]["effort"]
        assert "robustness" not in rep["plan"]
