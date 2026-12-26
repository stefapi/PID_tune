"""F01/F02 and T02: resolve declared settings independently of signal presence."""

import pyarrow as pa
import pytest

from pid_tune.analysis.capabilities import capabilities, convert
from pid_tune.blackbox.decode import physical
from pid_tune.blackbox.headers import Session, parameters, start_datetime


def session(version="2025.12.0", **headers):
    return Session(0, 0, {"Firmware revision": "Betaflight " + version, **headers}, 0)


def inspect(s, signals, warnings=()):
    batch = physical(pa.record_batch(signals), s)
    result = {
        "fields": {
            f.name: {"unit": f.metadata[b"unit"].decode()} for f in batch.schema
        },
        "warnings": warnings,
        "free_flight_ranges": [[0, 2]],
        "chirp": None,
    }
    return batch, capabilities(result, parameters(s), s.family)


def test_same_signals_in_both_resolutions_and_partial_axes():
    readings = []
    for mode, factor in [("0", 1), ("1", 10)]:
        batch, caps = inspect(
            session(blackbox_high_resolution=mode),
            {
                "gyroADC[0]": [-20 * factor, 12 * factor],
                "gyroUnfilt[0]": [-21 * factor, 15 * factor],
                "setpoint[0]": [10 * factor, 5 * factor],
                "setpoint[3]": [0, 850],
                "gyroADC[1]": [1 * factor, 2 * factor],
                "setpoint[2]": [0, 4 * factor],
                "axisP[0]": [0, 0],
                "axisD[0]": [1, 3],
            },
        )
        readings.append(batch.to_pydict())
        assert caps["mixer_throttle"] and not caps["rc_throttle_raw"]
        assert not caps["debug"] and not caps["setpoint_xyz"]
        axes = caps["axes"]
        assert axes["roll"]["free_flight_tracking"] and axes["roll"]["gyro_pair"]
        assert axes["roll"]["contributions"] == ["P", "D"]
        assert axes["pitch"]["gyro"] and not axes["pitch"]["tracking"]
        assert axes["pitch"]["tracking_blockers"] == ["missing:setpoint[1]"]
        assert axes["yaw"]["tracking_blockers"] == ["missing:gyroADC[2]"]
    assert readings[0] == readings[1]
    assert readings[0]["setpoint[3]"] == [0, 85]


def test_mechanical_hz_and_output_percent_preserve_nulls_and_outliers():
    batch, caps = inspect(
        session(motor_poles="12", motorOutput="100,1100"),
        {
            "eRPM[5]": [0, 360, None],
            "motor[5]": [100, 600, 1200],
            "rcCommand[3]": [1, 2, 3],
        },
    )
    assert caps["rc_throttle_raw"] and not caps["mixer_throttle"]
    conversions = caps["conversions"]
    assert convert(batch, conversions["motorHz[5]"]).to_pylist() == [0, 100, None]
    assert convert(batch, conversions["motorPercent[5]"]).to_pylist() == [0, 50, 110]
    assert batch.column("eRPM[5]").to_pylist() == [0, 360, None]


@pytest.mark.parametrize("poles", ["0", "1", "13", "-2", "14,14", "9" * 5000])
def test_invalid_metadata_blocks_only_dependent_conversions(poles):
    _, caps = inspect(
        session(motor_poles=poles, motorOutput="50,50", blackbox_high_resolution="0"),
        {"eRPM[1]": [0], "motor[1]": [1], "gyroADC[0]": [10]},
    )
    assert caps["axes"]["roll"]["gyro"]
    assert not caps["conversions"]
    assert caps["unavailable_conversions"] == {
        "motorHz[1]": "motor_poles:invalid",
        "motorPercent[1]": "motorOutput:invalid",
    }


def test_missing_resolution_or_bad_clock_never_qualifies_tracking():
    data = {"setpoint[0]": [0], "gyroADC[0]": [1], "eRPM[0]": [18]}
    for s in (session(), session(blackbox_high_resolution="2"), session("4.5.0")):
        _, caps = inspect(s, data)
        assert "unknown_scale:gyroADC[0]" in caps["axes"]["roll"]["tracking_blockers"]
        assert not caps["conversions"]
    _, caps = inspect(session(blackbox_high_resolution="1"), data, ["invalid_clock"])
    assert caps["axes"]["roll"]["tracking_blockers"] == ["invalid_clock"]
    assert caps["unavailable_conversions"]["motorHz[0]"] == "motor_poles:missing"


def test_header_aliases_vector_labels_and_unsupported_values():
    old = parameters(
        session("3.1.5", dynThrPID="15", gyro_lowpass_hz="100", rcRate="120")
    )
    assert old["gyro_lpf1_static_hz"] == {
        "raw": "100",
        "value": 100,
        "source": "gyro_lowpass_hz",
        "unit": "Hz",
        "state": "present",
    }
    assert old["rcRate"]["value"] == 120 and old["rc_rates"]["state"] == "unsupported"
    conflict = parameters(session("3.1.5", dynThrPID="10", tpa_rate="0"))["tpa_rate"]
    assert conflict["state"] == "ambiguous" and conflict["value"] is None
    assert conflict["conflict"] == {"dynThrPID": "10"}
    modern = parameters(
        session(
            ff_weight="0,10,0",
            pitchPID="1,2",
            iterm_relax="0",
            rpm_filter_harmonics="0",
            rates="0,0,0",
        )
    )
    assert modern["ff_weight"]["value"] == {"roll": 0, "pitch": 10, "yaw": 0}
    assert modern["pitchPID"]["state"] == "invalid"
    assert (
        modern["iterm_relax"]["state"]
        == modern["rpm_filter_harmonics"]["state"]
        == "disabled"
    )
    assert (
        modern["rates"]["state"] == "zero" and modern["rollPID"]["state"] == "missing"
    )
    unsupported = parameters(session("4.5.0", rollPID="1,2,3"))["rollPID"]
    assert unsupported["raw"] == "1,2,3" and unsupported["value"] is None
    assert (
        start_datetime(session(**{"Log start datetime": "2025-02-29T00:00:00"})) is None
    )
