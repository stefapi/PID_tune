import pyarrow as pa
import pytest

from pid_tune.blackbox.audit import Comparison, legacy_copy
from pid_tune.blackbox.headers import SIGNATURE, Session, sessions
from pid_tune.blackbox.orangebox import Parser


def test_legacy_throttle_gps_history_and_events(tmp_path):
    header = (
        SIGNATURE
        + b"""
H Data version:2
H I interval:128
H P interval:2
H minthrottle:1070
H Field I name:loopIteration,time,rcCommand[3]
H Field I signed:0,0,0
H Field I predictor:0,0,4
H Field I encoding:1,1,1
H Field P predictor:6,2,1
H Field P encoding:9,0,0
H Field H name:GPS_home[0],GPS_home[1]
H Field H predictor:0,0
H Field H encoding:0,0
H Field G name:time,GPS_coord[0],GPS_coord[1]
H Field G predictor:10,7,7
H Field G encoding:1,0,0
"""
    )
    # Reprise, I (temps 100, gaz -70 modulo 2**32), origine et position,
    # changement de mode, P (+10 us et +1 aux gaz), désarmement.
    body = bytes.fromhex(
        "45 0e 00 64 49 00 64 ba ff ff ff 0f 48 06 08 47 01 04 01 45 1e 01 00 50 14 02 45 0f 02"
    )
    path = tmp_path / "vectors.bbl"
    path.write_bytes(header + body)
    parser = Parser.load(str(path))
    frames = list(parser.frames())
    assert [r.data for r in frames] == [
        (0, 100, 1000),
        (3, 4),
        (101, 5, 3),
        (2, 110, 1001),
    ]
    assert [int(e.type) for e in parser.events] == [14, 30, 15]
    details = {}
    adapted = legacy_copy(path, next(sessions(path)), parser.event_ranges, details)
    assert adapted.read_bytes() == header + body[:19] + body[23:26]
    assert path.read_bytes() == header + body


def test_legacy_interval_does_not_change_payload(tmp_path):
    header = (
        SIGNATURE + b"\nH Firmware revision:Betaflight 2025.12.0\nH P interval:2\r\n"
    )
    body = b"I\x00E\x1e\x00\x00H P interval:2\n"
    path = tmp_path / "sample.bbl"
    path.write_bytes(header + body)
    session = next(sessions(path))
    copy = legacy_copy(path, session, [], {})
    assert copy.read_bytes() == header.replace(b"interval:2", b"interval:1/2") + body
    assert path.read_bytes() == header + body


def test_disagreement_and_missing_slow_values():
    candidate = pa.table({"time": [1, 2, 4, 5], "state": [None, 0, 1, 1]})
    check = Comparison(candidate, Session(0, 0, {"Field S name": "state"}, 0))
    block = check.add(pa.record_batch({"time": [1, 2, 3], "state": [0, 0, 0]}))
    assert block.column("state").to_pylist() == [None, 0, 0]
    check.add(pa.record_batch({"time": [5], "state": [0]}))
    report = check.report(True)
    assert report["status"] == "different"
    assert report["mismatches"] == {"state": 1}
    assert report["unobserved_slow"] == {"state": 1}
    assert report["candidate_only"] == report["reference_only"] == 1
    assert report["common_frames"] == 3


def test_duplicate_time_across_blocks():
    session = Session(0, 0, {}, 0)
    with pytest.raises(ValueError, match="clock"):
        Comparison(pa.table({"time": [1, 1]}), session)
    check = Comparison(pa.table({"time": [1, 2]}), session)
    for _ in range(2):
        check.add(pa.record_batch({"time": [1]}))
    assert check.report(True)["status"] == "invalid_reference_clock"


def test_short_varints_do_not_consume_partial_runs(tmp_path):
    from pid_tune.blackbox.orangebox.decoders import _signed_vb
    from pid_tune.blackbox.orangebox.reader import Reader

    path = tmp_path / "short.bbl"
    path.write_bytes(SIGNATURE + b"\nI\x00\x7f\x80\x01\x02")
    reader = Reader(str(path), 1)
    assert next(reader) == ord("I")
    assert reader.take_single_byte_values(2) == b"\x00\x7f"
    pos = reader.tell()
    assert reader.take_single_byte_values(2) is None
    assert reader.tell() == pos
    assert _signed_vb(reader) == 64
    assert reader.take_single_byte_values(2) is None
    assert _signed_vb(reader) == 1
