from contextlib import closing

import pyarrow as pa
import pytest

from pid_tune.analysis.timeline import timeline
from pid_tune.blackbox.headers import SIGNATURE, Session, sessions
from pid_tune.importer import Library

HEADER = (
    SIGNATURE
    + b"""
H Firmware revision:Betaflight 2025.12.0
H Data version:2
H I interval:4
H P interval:1
H Field I name:loopIteration,time,gyroADC[0]
H Field I signed:0,0,1
H Field I predictor:0,0,0
H Field I encoding:1,1,0
H Field P predictor:6,2,1
H Field P encoding:9,0,0
H Field S name:flightModeFlags
H Field S predictor:0
H Field S encoding:1
"""
)
END = b"E\xffEnd of log\x00"
PREFIX = b"S\x01I\x00\x0a\x04P\x02\x02"
SUFFIX = b"I\x04\x0c\x01P\x02\x02S\x01I\x08\x0e\x00"


def test_recover_at_intra_and_reset_slow(tmp_path):
    path = tmp_path / "recovery.bbl"
    # Invalid VB followed by an unaligned fake I and an orphan P.
    junk = b"P" + b"\x80" * 5 + b"I\x03\x0c\x01P\x02\x02"
    path.write_bytes(b"pad" + HEADER + PREFIX + junk + SUFFIX + END)
    cache = tmp_path / "cache"
    with closing(Library(cache)) as lib:
        s = lib.import_file(path)["sessions"][0]
    assert s["status"] == "partial"
    assert s["continuous_ranges"] == [[0, 2], [2, 4], [4, 5]]
    assert s["missing_frames"] == 4
    assert s["free_flight_ranges"] == [[0, 2], [4, 5]]
    assert s["armed_ranges"] == [[0, 2], [4, 5]]
    (damage,) = s["damage"]
    assert damage["offset"] == 3 + len(HEADER + PREFIX)
    assert damage["bytes"] == len(junk)
    assert damage["resume_offset"] == damage["offset"] + len(junk)
    assert damage["after_frames"] == 2
    table = pa.ipc.open_file(str(cache / s["arrow"])).read_all()
    assert table["gyroADC[0]"].to_pylist() == [2, 3, -1, 0, 0]
    assert table["flightModeFlags"].to_pylist() == [1, 1, None, None, 1]


@pytest.mark.parametrize("tail", [b"P\x80", b"E\xffEnd", b"I\x04\x80"])
def test_truncated_tail_keeps_valid_prefix(tmp_path, tail):
    path = tmp_path / "broken.bfl"
    path.write_bytes(HEADER + PREFIX + tail)
    with closing(Library(tmp_path / "cache")) as lib:
        s = lib.import_file(path)["sessions"][0]
    assert s["frames"] == 2
    assert s["status"] == "partial"
    assert "missing_end_marker" in s["warnings"]
    assert s["damage"][0]["resume_offset"] is None
    assert s["damage"][0]["bytes"] == len(tail)


def test_timeline_independent_of_batches():
    session = Session(
        0,
        0,
        {
            "Firmware revision": "Betaflight 2025.12.0",
            "debug_mode": "97",
            "blackbox_high_resolution": "0",
        },
        0,
    )
    data = pa.table(
        {
            "time": [0, 10, 20, 30, 40, 50],
            "flightModeFlags": [1, 65, 65, 65, 65, 1],
            "debug[0]": [0, -20000, -500, 500, 20000, 0],
            "setpoint[0]": [0, 1, 2, -1, -2, 0],
            "setpoint[1]": [0] * 6,
            "setpoint[2]": [0] * 6,
        }
    )
    expected = timeline(data, session)
    assert expected["chirp"][0]["axis"] == "roll"
    for size in (1, 2, 3, 4):
        assert (
            timeline(
                pa.Table.from_batches(data.to_batches(max_chunksize=size)), session
            )
            == expected
        )


def test_signature_at_block_boundary(tmp_path):
    path = tmp_path / "cross.bbl"
    path.write_bytes(b"x" * (1024**2 - 5) + HEADER + PREFIX + END)
    (s,) = sessions(path)
    assert s.offset == 1024**2 - 5


def test_recovery_does_not_send_corruption_to_external_decoder(tmp_path, monkeypatch):
    from pid_tune import importer

    monkeypatch.setattr(importer, "identity", lambda _: {"sha256": "test"})
    path = tmp_path / "truncated.bbl"
    path.write_bytes(HEADER + PREFIX + b"P\x80")
    with closing(Library(tmp_path / "cache", path, audit=True)) as lib:
        s = lib.import_file(path)["sessions"][0]
    assert s["orangebox_audit"]["status"] == "skipped_corrupt_input"
    assert "comparison_skipped" in s["warnings"]


def test_recovery_real_excerpt(tmp_path):
    from pathlib import Path

    source = Path(__file__).resolve().parents[1] / "data/blackbox/chirp/8.bbl"
    with source.open("rb") as f:
        clean = f.read(1_500_000)
    modified = clean[:450_000] + b"\xff" * 100 + clean[450_100:]
    cache = tmp_path / "cache"
    with closing(Library(cache)) as lib:
        path = tmp_path / "excerpt.bbl"
        path.write_bytes(clean)
        original = lib.import_file(path)["sessions"][0]
        path.write_bytes(modified)
        result = lib.import_file(path)["sessions"][0]
    assert original["frames"] == 39097
    assert result["frames"] == 39065
    assert result["missing_frames"] == 32
    gap, tail = result["damage"]
    assert gap["offset"] == 449965 and gap["resume_offset"] == 451158
    assert tail["resume_offset"] is None
    assert "missing_end_marker" in result["warnings"]
    expected = pa.ipc.open_file(str(cache / original["arrow"])).read_all()
    actual = pa.ipc.open_file(str(cache / result["arrow"])).read_all()
    split = gap["after_frames"]
    retained = pa.concat_tables([expected.slice(0, split), expected.slice(split + 32)])
    for name in actual.column_names:
        # S fields remain unknown while waiting for an explicit new state.
        column = actual[name]
        if column.null_count:
            assert name in {
                "flightModeFlags",
                "stateFlags",
                "failsafePhase",
                "rxSignalReceived",
                "rxFlightChannelsValid",
            }
        valid = column.is_valid()
        assert column.filter(valid).equals(retained[name].filter(valid))


def test_logging_resume_event_anchors_next_frame_and_resets_slow(tmp_path):
    path = tmp_path / "resume.bbl"
    resume = b"E\x0e\x04\x14"
    path.write_bytes(HEADER + PREFIX + resume + b"I\x04\x14\x00S\x01P\x02\x02" + END)
    with closing(Library(tmp_path / "cache")) as lib:
        record = lib.import_file(path)["sessions"][0]
    event, end = record["events"]
    assert event == {
        "offset": len(HEADER + PREFIX),
        "bytes": 4,
        "frame": 2,
        "type": 14,
        "data": {"loopIteration": 4, "time": 20},
    }
    assert end["frame"] == 4
    assert record["logging_pauses"] == 1 and record["missing_frames"] == 0
    assert record["armed_ranges"] == [[0, 2], [3, 4]]
    assert record["free_flight_ranges"] == [[0, 2], [3, 4]]
