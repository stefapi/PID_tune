import os
import shutil
from contextlib import closing
from pathlib import Path

import pyarrow as pa
import pytest

from pidcore import importer
from pidcore.decoders import physical
from pidcore.headers import SIGNATURE, Session, nominal_hz, parameters, sessions
from pidcore.timeline import timeline

ROOT = Path(__file__).resolve().parents[2]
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
    assert result["armed_ranges"] == [[0, 4]]
    assert result["chirp"][0]["start"] == 1
    assert "invalid_clock" in result["warnings"]
    assert timeline(data, Session(0, 0, {}, 0))["chirp"] is None


def test_interrupted_mixed_import(tmp_path, monkeypatch):
    path = tmp_path / "mixed.BfL"
    valid = SIGNATURE + b"\nH Field I name:time\nI"
    bad = SIGNATURE + b"\nH Field I name:broken\nI"
    path.write_bytes(valid + bad + valid)
    monkeypatch.setattr(importer, "identity", lambda _: {})
    monkeypatch.setattr(
        importer, "compare_sample", lambda *_: {"status": "sample_agrees"}
    )
    attempts = []

    def reference(_, exe, session):
        attempts.append(session.offset)
        yield pa.record_batch({"time": [1, 2]})
        if len(attempts) == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(importer, "reference", reference)
    cache = tmp_path / "cache"
    with closing(importer.Library(cache, path)) as lib:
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


@pytest.mark.skipif(
    not os.getenv("PIDCORE_CORPUS"), reason="requires blackbox_decode and local logs"
)
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("20250907_aosmini_00.bbl", 507783),
        ("20250907_apex5_00.bbl", 595169),
        ("20250907_flipmini_00.bbl", 493462),
        ("20250908_flipmini_00.bbl", 569611),
        ("20250918_aosmini_00.bbl", 602761),
        ("20250918_aosmini_01.bbl", 659380),
        ("8.bbl", 411941),
        ("good_tune.BBL", 154317),
        ("stock_tune.BFL", 520342),
    ],
)
def test_corpus(tmp_path, name, expected):
    exe = shutil.which("blackbox_decode")
    assert exe
    cache = tmp_path / "cache"
    modern = name.endswith(".bbl")
    path = (ROOT / "data/blackbox/chirp" if modern else ROOT) / name
    with closing(importer.Library(cache, Path(exe), audit=True)) as lib:
        records = lib.import_file(path)["sessions"]
    assert len(records) == (14 if name == "stock_tune.BFL" else 1)
    (s,) = [r for r in records if r["status"] != "empty"]
    assert s["status"] != "error", s.get("error")
    audit = s["orangebox_audit"]
    assert audit["status"] == "full_agreement", audit
    assert audit["common_frames"] == s["frames"] == expected
    if not modern:
        assert "missing_setpoint" in s["warnings"]
        assert s["chirp"] is None
        return
    assert s["gaps"] == 0
    assert audit["unobserved_slow"]["flightModeFlags"] == 1
    assert s["reference_adaptations"].get("p_interval", "1/2") == "1/2"
    assert [x["axis"] for x in s["chirp"]] == ["roll", "pitch", "yaw"] * 2
    assert s["nominal_hz"] == 2000
    assert not s["capabilities"]["tuning"]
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
