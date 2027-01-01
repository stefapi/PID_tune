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
    assert parameters(session)["rollPID"]["state"] == "unsupported"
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
