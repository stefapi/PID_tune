"""TRYP FPV v3 mixes absolute I-frame ticks and unit P-frame predictions."""

import pyarrow as pa
import pytest

from pid_tune.analysis.timeline import timeline
from pid_tune.blackbox.firmware import TRYP, advisor_supported
from pid_tune.blackbox.headers import Session, nominal_hz, parameters, scale

HEADERS = {
    "Firmware revision": "Betaflight 2026.12.0 (TRYPSIM TrypFC) SIMULATOR",
    "Board information": "TRYP SIMULATOR",
    "tryp_bf_version": "3",
    "I interval": "32",
    "P interval": "1/1",
    "frameIntervalI": "32",
    "frameIntervalPNum": "1",
    "frameIntervalPDenom": "16",
    "Field P predictor": "6,1,1",
    "looptime": "125",
    "pid_process_denom": "1",
    "blackbox_high_resolution": "0",
    "motorOutput": "48,2047",
    "rollPID": "45,80,30,40,120",
}


def simulate(indices, flags=1, period=2000, omit=None):
    columns = {
        "time": [1000000 + i * period for i in indices],
        "loopIteration": [i // 32 * 512 + i % 32 for i in indices],
        "flightModeFlags": [flags] * len(indices),
        "rxSignalReceived": [1] * len(indices),
        "rxFlightChannelsValid": [1] * len(indices),
        "failsafePhase": [0] * len(indices),
        **{f"setpoint[{i}]": [0] * len(indices) for i in range(3)},
    }
    if omit:
        del columns[omit]
    data = pa.table(columns)
    session = Session(0, 0, HEADERS, 0)
    result = timeline(data, session)
    for size in (31, 32, 33):
        split = pa.Table.from_batches(data.to_batches(max_chunksize=size))
        assert timeline(split, session) == result
    return result


def test_tryp_simulator_profile():
    session = Session(0, 0, HEADERS, 0)
    assert session.family == TRYP
    assert scale("gyroADC[0]", session) == (1, "deg/s")
    assert scale("setpoint[3]", session) == (0.1, "%")
    assert parameters(session)["motorOutput"]["value"] == {"min": 48, "max": 2047}
    assert parameters(session)["rollPID"]["value"] == {"P": 45, "I": 80, "D": 30}
    assert not advisor_supported({"family": session.family})
    result = simulate(range(97))
    assert result["measured_hz"] == result["nominal_hz"] == 500
    assert result["missing_frames"] == 0
    assert result["warnings"] == []
    assert result["free_flight_ranges"] == [[0, 97]]


def test_tryp_real_interruptions_and_unverified_modes():
    result = simulate([*range(32), *range(64, 96)])
    assert result["missing_frames"] == 32
    assert result["continuous_ranges"] == [[0, 32], [32, 64]]
    assert "unexpected_sample_rate" in simulate(range(64), period=1000)["warnings"]
    assert not simulate(range(64), flags=65)["free_flight_ranges"]
    assert not simulate(range(64), omit="rxSignalReceived")["free_flight_ranges"]


@pytest.mark.parametrize(
    "key",
    [
        "Board information",
        "Firmware revision",
        "tryp_bf_version",
        "frameIntervalPDenom",
        "Field P predictor",
    ],
)
def test_tryp_does_not_override_other_firmwares_or_layouts(key):
    headers = HEADERS.copy()
    del headers[key]
    assert Session(0, 0, headers, 0).family == "unknown"
    assert nominal_hz(headers) == 8000


def test_tryp_invalid_or_conflicting_settings():
    from pid_tune.blackbox.settings import resolve

    headers = dict(HEADERS, pitchPID="47,84,34,46,125", yawPID="45,80,0,0,120")
    for raw in ("45,80,30", "45,80,30,29,120", "256,80,30,40,120", "45,80,30,40,-1"):
        result = resolve(dict(headers, rollPID=raw), TRYP)
        assert result["rollPID"]["state"] == "invalid"
        assert result["ff_weight"]["value"] is None
        assert result["d_max"]["value"] is None
    result = resolve(
        dict(headers, d_max="41,46,0", dterm_lpf1_static_hz="75", dterm_lpf_hz="90"),
        TRYP,
    )
    assert result["d_max"]["state"] == "ambiguous"
    assert result["dterm_lpf1_static_hz"]["state"] == "ambiguous"


@pytest.mark.parametrize(
    ("suffix", "axis", "count"), [("131950", "yaw", 18316), ("132818", "roll", 12800)]
)
def test_tryp_advisor(tmp_path, suffix, axis, count):
    from contextlib import closing
    from pathlib import Path

    from pid_tune import advisor
    from pid_tune.advisor.hypotheses import suggest
    from pid_tune.analysis.configuration import read
    from pid_tune.blackbox.settings import SETTINGS
    from pid_tune.importer import Library

    path = (
        Path(__file__).resolve().parents[1]
        / "data/blackbox/tryp"
        / f"TRYP_20270101_{suffix}.bbl"
    )
    with closing(Library(tmp_path)) as library:
        record = library.import_file(path)
    session = dict(record["sessions"][0], file=path.name, sha256=record["sha256"])
    assert session["warnings"] == []
    assert session["free_flight_frames"] == count
    assert session["capabilities"]["compatibility"]["advisor_eligible"]
    assert advisor_supported(session)
    assert not advisor_supported(dict(session, firmware="Betaflight 2026.12.0"))
    for name, value in {
        "rollPID": {"P": 45, "I": 80, "D": 30},
        "pitchPID": {"P": 47, "I": 84, "D": 34},
        "yawPID": {"P": 45, "I": 80, "D": 0},
        "d_max": {"roll": 40, "pitch": 46, "yaw": 0},
        "ff_weight": {"roll": 120, "pitch": 125, "yaw": 120},
        "gyro_lpf1_dyn_hz": {"min": 250, "max": 500},
        "dterm_lpf1_dyn_hz": {"min": 75, "max": 150},
        "tpa_rate": 65,
        "tpa_breakpoint": 1350,
    }.items():
        assert read(session, name, SETTINGS[name]).value == value
    report = advisor.analyze_session(tmp_path, session)
    plan = report["plan"]
    assert not plan["synthesis"]["proposals"]
    assert {r["stage"]: r["current"] for r in plan["filters"]["stages"]} == {
        "gyro_lpf1": 500,
        "gyro_lpf2": 500,
        "dterm_lpf1": 150,
        "dterm_lpf2": 150,
    }
    hints = [r["hypothesis"] for r in plan["gains"]["rows"] if r.get("hypothesis")]
    assert len(hints) == 1
    h = hints[0]
    assert (h["parameter"], h["current"], h["lower"], h["upper"], h["confidence"]) == (
        axis + "PID.I",
        80,
        78,
        79,
        "low",
    )
    session["parameters"]["looptime"]["value"] = 250
    suggest(session, report["context"], plan)
    assert not any(r.get("hypothesis") for r in plan["gains"]["rows"])
