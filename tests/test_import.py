import csv
import hashlib
import json
import os
import shutil
from contextlib import closing
from pathlib import Path

import numpy as np
import pyarrow as pa
import pytest

from pid_tune import importer
from pid_tune.analysis.explorer import Traces
from pid_tune.analysis.navigation import Selection
from pid_tune.analysis.timeline import timeline
from pid_tune.analysis.tracking import tracking
from pid_tune.blackbox.decode import physical
from pid_tune.blackbox.headers import (
    SIGNATURE,
    Session,
    nominal_hz,
    parameters,
    sessions,
)

ROOT = Path(__file__).resolve().parents[1]
MODERN = {
    "Firmware revision": "Betaflight 2025.12.0",
    "debug_mode": "97",
    "blackbox_high_resolution": "1",
}


def test_units():
    session = Session(0, 0, MODERN, 0)
    batch = physical(
        pa.record_batch({"gyroADC[0]": [-125], "setpoint[3]": [750], "eRPM[1]": [17]}),
        session,
    )
    assert batch.to_pylist() == [
        {"gyroADC[0]": -12.5, "setpoint[3]": 75, "eRPM[1]": 17}
    ]
    assert batch.schema.field(0).metadata[b"unit"] == b"deg/s"
    for p in ("1/2", "2"):
        assert (
            nominal_hz({"looptime": "125", "pid_process_denom": "2", "P interval": p})
            == 2000
        )


def test_parameters():
    values = parameters(
        Session(0, 0, {**MODERN, "iterm_relax": "0", "tpa_rate": "0"}, 0)
    )
    assert values["iterm_relax"]["state"] == "disabled"
    assert values["tpa_rate"]["state"] == "zero"
    assert values["motor_poles"]["state"] == "missing"
    assert parameters(Session(0, 0, {}, 0))["motor_poles"]["state"] == "unsupported"


def test_clock_and_chirp():
    data = pa.table(
        {
            "time": [0, 500, 1000, 2500, 2500, 10],
            "flightModeFlags": [1, 65, 65, 1, 0, 0],
            "debug[0]": [0, -20000, 20000, 0, 0, 0],
        }
    )
    result = timeline(data, Session(0, 0, MODERN, 0))
    assert result["continuous_ranges"] == [[0, 3], [3, 4], [4, 5], [5, 6]]
    assert result["armed_ranges"] == [[0, 3], [3, 4]]
    assert result["chirp"][0]["start"] == 1
    assert "invalid_clock" in result["warnings"]
    assert timeline(data, Session(0, 0, {}, 0))["chirp"] is None


def test_interrupted_mixed_import(tmp_path, monkeypatch):
    path = tmp_path / "mixed.BfL"
    valid = SIGNATURE + b"\nH Field I name:time\nI"
    bad = SIGNATURE + b"\nH Field I name:broken\nI"
    path.write_bytes(valid + bad + valid)
    attempts = []

    def interrupted(_, session, output, raw, check):
        attempts.append(session.offset)
        batch = physical(pa.record_batch({"time": [1, 2]}), session)
        with pa.ipc.new_file(str(output), batch.schema) as writer:
            writer.write_batch(batch)
            if len(attempts) == 2:
                raise KeyboardInterrupt
        return [], [], True

    monkeypatch.setattr(importer, "write_orange", interrupted)
    cache = tmp_path / "cache"
    with closing(importer.Library(cache)) as lib:
        with pytest.raises(KeyboardInterrupt):
            lib.import_file(path)
        assert len(list(cache.glob("*.arrow"))) == 1
        report = lib.import_file(path)
        first, broken, last = report["sessions"]
        assert first["cached"] and not last["cached"]
        assert broken["status"] == "error"
        assert attempts == [0, len(valid + bad), len(valid + bad)]
        assert lib.import_file(path, {report["sha256"]})["duplicate"]
        assert path.read_bytes() == valid + bad + valid


def assert_viewer_data(path: Path, expected: dict):
    # Rebuild the viewer's integer values from normalized Arrow data.
    digest = hashlib.sha256()
    with pa.memory_map(str(path), "r") as source:
        reader = pa.ipc.open_file(source)
        assert reader.schema.names == expected["fields"].split(",")
        for i in range(reader.num_record_batches):
            batch = reader.get_batch(i)
            columns = []
            for field, col in zip(batch.schema, batch.columns):
                values = col.to_numpy(zero_copy_only=False)
                factor = float(field.metadata[b"raw_scale"])
                raw = np.rint(values / factor)
                assert np.array_equal(raw * factor, values, equal_nan=True)
                columns.append(raw)
            digest.update(np.column_stack(columns).astype("<f8", copy=False).tobytes())
    assert digest.hexdigest() == expected["sha256"]


@pytest.mark.parametrize(
    ("path", "length"),
    [
        (ROOT / "data/blackbox/chirp/8.bbl", 15063),
        (ROOT / "data/blackbox/good_tune.bbl", 10036),
    ],
    ids=["modern", "legacy"],
)
def test_short_reference(tmp_path, path, length):
    expected = json.loads(Path(__file__).with_name("excerpts.json").read_text())[
        path.name
    ]
    excerpt = tmp_path / path.name
    with path.open("rb") as f:
        excerpt.write_bytes(f.read(length) + b"E\xffEnd of log\x00")
    cache = tmp_path / "cache"
    with closing(importer.Library(cache)) as lib:
        report = lib.import_file(excerpt)
    assert report["sha256"] == expected["source"]
    (session,) = report["sessions"]
    assert session["frames"] == expected["frames"] == 256
    assert not session["damage"] and not expected["rejected"]
    assert "missing_end_marker" not in session["warnings"]
    assert_viewer_data(cache / session["arrow"], expected)


def assert_tracking(cache, session, modern):
    data = Traces(cache / session["arrow"], session, [])
    ref = Selection(
        int(data.x[0]), int(data.x[-1]) + 1, (), 0, "PID tracking", ("gyroADC[0]",)
    ).encode(data)
    result = tracking(cache, session, ref)
    if not modern:
        for i, axis in enumerate(result.axes):
            assert axis.metrics is None and f"missing:setpoint[{i}]" in axis.blockers
        return
    ranges = [(a, b) for a, b in session["free_flight_ranges"] if b - a > 1]
    duration = sum(int(data.time[b - 1] - data.time[a]) for a, b in ranges)
    with pa.memory_map(str(cache / session["arrow"]), "r") as source:
        table = pa.ipc.open_file(source).read_all()
        for i, axis in enumerate(result.axes):
            target = table.column(f"setpoint[{i}]").to_numpy()
            gyro = table.column(f"gyroADC[{i}]").to_numpy()
            error = target.astype(float) - gyro
            area = sum(np.trapezoid(error[a:b] ** 2, data.time[a:b]) for a, b in ranges)
            m = axis.metrics
            assert m is not None and m.runs == len(ranges) and m.duration_us == duration
            assert m.rms == pytest.approx(np.sqrt(area / duration))
            assert m.peak_error == error[m.peak_frame]
            assert any(a <= m.peak_frame < b for a, b in ranges)
            trace = axis.trace
            assert trace and trace.time_ms[0] >= -100 and trace.time_ms[-1] <= 100
            stop = trace.first + len(trace.time_ms)
            assert any(a <= trace.first < stop <= b for a, b in ranges)
            np.testing.assert_array_equal(trace.target, target[trace.first : stop])
            np.testing.assert_array_equal(trace.gyro, gyro[trace.first : stop])
            assert trace.time_ms[m.peak_frame - trace.first] == 0
            for e in axis.maneuvers:
                assert any(a <= e.first < e.anchor < e.stop <= b for a, b in ranges)
                assert e.time_ms[e.anchor - e.first] == 0
                assert e.at_us == data.time[e.anchor] and e.throttle is not None
                assert (e.rebound is not None) == (e.kind == "stop")
                np.testing.assert_array_equal(e.target, target[e.first : e.stop])
                np.testing.assert_array_equal(e.gyro, gyro[e.first : e.stop])
            detail = axis.contributions
            assert detail and detail.i_limit is None
            ff = detail.terms[-1]
            assert ff.state == ("active" if detail.ff_weight else "zero")
            assert ff.duration_us == duration
            assert all(
                any(a <= item.span.first < item.span.stop <= b for a, b in ranges)
                for item in (*detail.gestures, *detail.transverse)
            )
            assert len(axis.evidence) == 5
            p, _, d, f, radio = axis.evidence
            assert p.primary.value == m.rms and d.counterpart.count == detail.windows
            if "rcCommand[0]" in session["fields"]:
                assert radio.paired and radio.counterpart.value == pytest.approx(m.rms)
                assert "term_zero" in f.limits
            else:
                assert not radio.paired and "missing_rc" in radio.limits
            for item in axis.evidence:
                for measure in (item.primary, item.counterpart, *item.context):
                    assert 0 <= measure.count <= measure.eligible
                    assert (measure.value is None) == (measure.count == 0)
                    assert all(
                        any(a <= left < right <= b for a, b in ranges)
                        for left, right in measure.ranges
                    )
            response = axis.response
            assert response is not None
            spectrum = response.spectrum
            assert len(spectrum.starts) >= 12
            assert all(
                any(a <= first and first + spectrum.size <= b for a, b in ranges)
                for first in spectrum.starts
            )
            assert np.all(spectrum.votes[spectrum.accepted] >= 3)
            assert np.isnan(spectrum.transfer[~spectrum.accepted]).all()
            assert response.step is None and response.refusal == "bandwidth"
            facts = axis.frequency_facts
            assert facts and facts.wiener_refusal == "bandwidth"
            assert facts.windows == len(spectrum.starts)
    return result


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="requires local logs")
@pytest.mark.parametrize(
    ("name", "expected"),
    json.loads(Path(__file__).with_name("viewer.json").read_text()).items(),
)
def test_corpus(tmp_path, name, expected):
    exe = None
    if os.getenv("PIDCORE_AUDIT"):
        binary = shutil.which("blackbox_decode")
        assert binary
        exe = Path(binary)
    cache = tmp_path / "cache"
    modern = name not in {"good_tune.bbl", "stock_tune.bfl"}
    path = ROOT / "data/blackbox" / ("chirp" if modern else "") / name
    with closing(importer.Library(cache, exe)) as lib:
        record = lib.import_file(path)
    assert record["sha256"] == expected["source"]
    records = record["sessions"]
    assert len(records) == (14 if name == "stock_tune.bfl" else 1)
    (s,) = [r for r in records if r["status"] != "empty"]
    assert s["status"] != "error", s.get("error")
    assert s["decoder"] == "orangebox"
    settings = s["parameters"]
    caps = s["capabilities"]
    assert all(
        p["state"] not in {"invalid", "ambiguous", "missing"}
        for k, p in settings.items()
        if k != "iterm_limit"
    )
    assert settings["iterm_limit"]["state"] == ("missing" if modern else "unsupported")
    assert all(a["gyro"] and a["tracking"] == modern for a in caps["axes"].values())
    assert caps["mixer_throttle"] == modern
    assert settings["tpa_rate"]["source"] == ("tpa_rate" if modern else "dynThrPID")
    assert ("motorHz[0]" in caps["conversions"]) == modern
    assert "motorPercent[0]" in caps["conversions"]
    if name == "8.bbl":
        assert s["start_datetime"] is None
        assert settings["rollPID"]["value"] == {"P": 64, "I": 80, "D": 44}
        assert caps["axes"]["yaw"]["contributions"] == ["P", "I", "F"]
    if name == "20250918_aosmini_00.bbl":
        assert s["start_datetime"].startswith("2025-09-18T08:41:43")
        assert settings["ff_weight"]["state"] == "zero"
    assert s["missing_frames"] == s["loop_counter_returns"] == s["duplicate_loops"] == 0
    assert s["free_flight_frames"] > 0
    cursor = 0
    breaks = {item["frame"] for item in s["interruptions"]}
    for segment in s["flight_segments"]:
        assert cursor == segment["start"] < segment["end"]
        cursor = segment["end"]
        breaks.discard(cursor)
    assert cursor == s["frames"] and not breaks
    for start, end in s["free_flight_ranges"]:
        assert any(a <= start < end <= b for a, b in s["armed_ranges"])
        assert all(end <= c["start"] or start >= c["end"] for c in s["chirp"] or [])
    if name == "stock_tune.bfl":
        assert s["gaps"] == 788
    assert s["frames"] == expected["frames"] and expected["rejected"] == 0
    if exe:
        audit = s["orangebox_audit"]
        assert audit["status"] == "full_agreement", audit
        assert audit["common_frames"] == s["frames"]
    else:
        assert "orangebox_audit" not in s
    assert_viewer_data(cache / s["arrow"], expected)
    session = dict(s, file=name, sha256=record["sha256"])
    analysis = assert_tracking(cache, session, modern)
    from pid_tune.analysis.diagnostics import analyze_session as diagnose

    report = diagnose(cache, session)
    assert len(report.coverage) == 15
    assert bool(report.cards) == modern
    assert len({card.key for card in report.cards}) == len(report.cards)
    for card in report.cards:
        assert 0 < card.count <= card.eligible and card.proofs
        for proof in card.proofs:
            assert any(
                a <= proof.first <= proof.anchor < proof.stop <= b
                for a, b in s["free_flight_ranges"]
            )
    del report
    from pid_tune.advisor import analyze_session as advise

    advisor = advise(cache, session, "preserve")
    assert len(advisor["cards"]) == 22
    data = Traces(cache / session["arrow"], session, [])
    for card in advisor["cards"]:
        assert card["direction"] is None
        ids = card["passage_ids"]
        if ids:
            assert len(ids) == card["eligible"]
            passages = advisor["passages"]
            assert sum(passages[k]["hit"] for k in ids) == card["count"]
            assert (
                passages[ids[0]]["reference"]
                == advisor["evidence"][card["evidence_ids"][0]]["reference"]
            )
            for key in ids:
                a = passages[key]
                assert Selection.decode(a["reference"], data).pins == (a["anchor"],)
                assert bool(a["witnesses"]) == (a["witness_status"] == "matched")
                for w in a["witnesses"]:
                    assert w["passage_id"] in ids and w["passage_id"] != key
                    b = passages[w["passage_id"]]
                    assert w["counterexample"] == (a["hit"] and not b["hit"])
                    assert 1 <= w["rank"] <= 5
        if not modern:
            assert card["reason"] == "unsupported_firmware"
        for key in card["evidence_ids"]:
            source = Selection.decode(advisor["evidence"][key]["reference"], data)
            start, stop = data.interval(source.start, source.end)
            assert any(
                a <= start <= source.pins[0] < stop <= b
                for a, b in s["free_flight_ranges"]
            )
    if name == "20250907_aosmini_00.bbl":
        from pid_tune.analysis.events import PROFILE
        from pid_tune.storage.annotations import Identity, Review, save

        def roll(report):
            return next(
                c
                for c in report["cards"]
                if c["rule_id"] == "pid.stop" and c["scope"]["axis"] == "roll"
            )

        card = roll(advisor)
        assert (card["count"], card["eligible"]) == (3, 8)
        ref = Selection.decode(
            advisor["evidence"][card["evidence_ids"][0]]["reference"], data
        )
        from pid_tune.analysis.events import analyze_session as detect

        event = next(
            e
            for e in detect(cache, session).events
            if e.axis == "roll" and e.anchor == ref.pins[0]
        )
        save(cache, session, Identity.of(PROFILE, event), 0, Review("excluded"))
        updated = advise(cache, session)
        assert updated["excluded_events"] == 1
        assert roll(updated)["revision"] != card["revision"]
        assert all(p["anchor"] != event.anchor for p in updated["passages"].values())
        assert (roll(updated)["count"], roll(updated)["eligible"]) == (2, 7)
    if not modern:
        assert "missing_setpoint" in s["warnings"]
        assert s["chirp"] is None
        return
    from pid_tune.analysis.events import analyze_session as flight_events

    timeline_events = flight_events(cache, s).events
    with (ROOT / "data/reference/arrets-reference.csv").open() as f:
        reference = {
            (r["axis"], int(r["at_us"]))
            for r in csv.DictReader(f)
            if r["file"] == path.name
        }
    assert {(e.axis, e.at_us) for e in timeline_events if e.kind == "stop"} == reference
    assert all(
        any(
            a <= e.view[0] <= e.first <= e.anchor < e.stop <= e.view[1] <= b
            for a, b in s["free_flight_ranges"]
        )
        for e in timeline_events
    )
    with (ROOT / "data/reference/diagnostic-evenements.csv").open() as f:
        counts = next(r for r in csv.DictReader(f) if r["file"] == path.name)
    assert len(timeline_events) == int(counts["events"])
    assert len({e.passage for e in timeline_events}) == int(counts["passages"])
    with (ROOT / "data/reference/diagnostic-reponses.csv").open() as f:
        records = {
            (int(row["frame"]), row["axis"]): row
            for row in csv.DictReader(f)
            if row["file"] == path.name
        }
    for event in timeline_events:
        if event.kind == "stop":
            result = event.response
            row = records.pop((event.anchor, event.axis))
            assert result.end == row["end"]
            assert result.inverse_held == (row["inverse_held"] == "True")
            assert result.rebound == (row["rebound_candidate"] == "True")
            assert result.maximum_deg == pytest.approx(
                float(row["maximum_deg"]), abs=1e-5
            )
            assert len(result.contacts) == int(row["contacts"])
            assert result.trace.observed_ms[-1] == result.duration_ms
        for band in event.bands:
            row = records.pop((event.anchor, band.axis))
            assert (band.reason or "paired") == row["end"]
            if not band.reason:
                assert band.gyro[1] == pytest.approx(float(row["gyro_after"]), abs=1e-5)
    assert not records
    assert s["gaps"] == 0
    assert s["chirp_debug_configured"] and s["chirp_supported_by_family"]
    assert sum(seg["chirp_confirmed"] is True for seg in s["flight_segments"]) >= 6
    assert "unconfirmed_chirp" not in s["warnings"]
    if exe:
        assert audit["unobserved_slow"]["flightModeFlags"] == 1
    assert [x["axis"] for x in s["chirp"]] == ["roll", "pitch", "yaw"] * 2
    assert s["nominal_hz"] == 2000
    assert not s["capabilities"]["tuning"]
    from pid_tune.analysis.chirp import analyze_session, combine

    sweeps = analyze_session(cache, s)
    assert len(sweeps) == 6
    assert all(
        not q.reason
        and not q.rejected
        and q.stop - q.first in (39999, 40000)
        and abs(q.duration * s["measured_hz"] - (q.stop - q.first)) < 20
        for q in sweeps
    )
    from pid_tune.analysis.confrontation import compare, prepare

    with (ROOT / "data/reference/diagnostic-confrontation.csv").open() as f:
        baseline = {
            (r["axis"], r["selection"]): r
            for r in csv.DictReader(f)
            if r["file"] == path.name
        }
    options, contexts = prepare(cache, session, sweeps, analysis)
    assert len(options) == len(baseline) == 6
    for axis in ("roll", "pitch", "yaw"):
        chosen = [q for q in sweeps if q.axis == axis]
        ref = combine(chosen)
        for key in ("all", "moderate"):
            row = baseline[axis, key]
            free = options[axis, key]
            result = compare(ref.curve, free, [contexts[q.first] for q in chosen])
            assert (result.blocker or "ok") == row["status"]
            assert int(row["windows"]) == free.windows
            assert int(row["common"]) == result.common.sum()
            assert int(row["used"]) == np.isfinite(result.delta).sum()
            assert np.isnan(result.delta[~result.common]).all()
            if path.name == "8.bbl":
                assert result.common.any() and result.blocker == "feedforward"
            if result.blocker:
                assert result.median_pct is None
            else:
                assert result.median_pct == pytest.approx(
                    float(row["median_pct"]), abs=0.0051
                )
        assert ref and ref.curve.bands
        if path.name == "8.bbl" and axis == "roll":
            assert ref.curve.status == "gap" and ref.curve.cutoff_hz is None
        else:
            assert ref.curve.cutoff_hz is not None
    if path.name == "8.bbl":
        # First I frame. Unsigned time, ZigZag gyro, motorOutput minimum 48.
        with path.open("rb") as source:
            source.seek(next(sessions(path)).data_start)
            assert source.read(47) == bytes.fromhex(
                "4900cdbe920700010700000004030000000000000003062c0104221d0a9a2000000000000000008e012c2624110f11"
            )
        row = (
            pa.ipc.open_file(str(cache / s["arrow"]))
            .get_batch(0)
            .slice(0, 1)
            .to_pylist()[0]
        )
        assert row["flightModeFlags"] is None
        assert row["time"] == 14982989
        assert row["axisP[2]"] == -4
        assert row["gyroADC[0]"] == -0.2
        assert row["motor[0]"] == 48 + 142
        assert row["motor[1]"] == 190 + 22
        assert row["eRPM[1]"] == 15


def test_standalone_corruption_and_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    header = (
        SIGNATURE
        + b"""
H Data version:2
H I interval:32
H P interval:1
H Field I name:loopIteration,time,gyroADC[0]
H Field I signed:0,0,1
H Field I predictor:0,0,0
H Field I encoding:1,1,0
"""
    )
    valid = header + b"I\x00\x64\x03I\x20\x70\x02"
    path = tmp_path / "mixed.BBL"
    path.write_bytes(valid + header + b"I\x01\x80" + valid)
    with closing(importer.Library(tmp_path / "cache")) as lib:
        assert lib.versions["reference"] is None
        first, broken, last = lib.import_file(path)["sessions"]
        assert first["frames"] == last["frames"] == 2
        assert broken["status"] == "error"
        assert not first["cached"]
        assert lib.import_file(path)["sessions"][0]["cached"]


def test_cli_modes_keep_orangebox_values(tmp_path, monkeypatch, capsys):
    import sys

    from pid_tune import cli
    from pid_tune.blackbox import audit

    path = tmp_path / "short.bbl"
    path.write_bytes(
        b"\xfc"
        + SIGNATURE
        + b"""
H Data version:2
H I interval:32
H P interval:1
H Field I name:loopIteration,time,gyroADC[0]
H Field I signed:0,0,1
H Field I predictor:0,0,0
H Field I encoding:1,1,0
I\x00\x64\x03"""
    )
    cache = tmp_path / "cache"
    args = ["pid-tune", "--cache", str(cache), str(path)]
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(sys, "argv", args)
    assert cli.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["versions"]["reference"] is None
    original = report["files"][0]["sessions"][0]
    assert original["offset"] == 1

    def fake_reference(*_):
        yield pa.record_batch(
            {"loopIteration": [0], "time": [100], "gyroADC[0]": [999]}
        )

    monkeypatch.setattr(importer, "identity", lambda _: {"sha256": "fake"})
    monkeypatch.setattr(audit, "reference", fake_reference)
    for mode, key in [("--quick", "orangebox_sample"), ("--audit", "orangebox_audit")]:
        monkeypatch.setattr(sys, "argv", [*args, mode, "--decoder", "fake"])
        assert cli.main() == 0
        result = json.loads(capsys.readouterr().out)["files"][0]["sessions"][0]
        assert result[key]["mismatches"] == {"gyroADC[0]": 1}
        assert "decoder_disagreement" in result["warnings"]
        assert not result["cached"]
        assert (cache / result["arrow"]).read_bytes() == (
            cache / original["arrow"]
        ).read_bytes()
