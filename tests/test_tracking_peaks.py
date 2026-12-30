"""Peak sensitivity is per axis, mode and session, never across boundaries."""

import os
from contextlib import closing
from pathlib import Path

import pyarrow as pa
import pytest

from pid_tune.analysis.sensitivity import measure
from pid_tune.importer import Library


@pytest.mark.parametrize("size", [1, 3, 20])
def test_peak_boundaries(size):
    table = pa.table(
        {
            "time": [0, 1000, 2000, 152000, 152001, 153000, 154000, 155000],
            "setpoint[0]": [0] * 8,
            "gyroADC[0]": [20, 1, 7, None, 2, 4, 50, 80],
            "motor[0]": [20, 20, 20, 20, 0, 20, 0, 0],
            "motor[1]": [20] * 8,
        }
    )
    segments = [
        {"start": a, "end": b, "mode": mode, "excluded": reason}
        for a, b, mode, reason in (
            (0, 1, "acro", "unknown_state"),
            (1, 5, "acro", None),
            (5, 6, "acro", None),
            (6, 7, "angle", "angle"),
            (7, 8, "acro", "chirp_requested"),
        )
    ]
    report = measure(
        lambda: iter(table.to_batches(max_chunksize=size)), segments, 0, {"max": 20}
    )
    acro = report["acro"]["roll"]
    assert acro["full"]["frames"] == 4
    assert acro["full"]["relative_pct"] is None
    peak = acro["peak"]
    assert (peak["first"], peak["frame"], peak["stop"]) == (1, 2, 4)
    assert peak["motor_limit_frames"] == 3
    assert acro["outside_peak"]["frames"] == 2
    assert acro["outside_peak"]["rms_dps"] == 3.162
    angle = report["angle"]["roll"]
    assert angle["peak"]["frame"] == 6
    assert angle["outside_peak"]["rms_dps"] is None


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="Real flights")
def test_two_sessions(tmp_path):
    with closing(Library(tmp_path)) as library:
        file = Path(__file__).resolve().parents[1] / "data/blackbox/i_09.bbl"
        a, b = library.import_file(file)["sessions"]
        for s in (a, b):
            r = s["tracking_sensitivity"]["acro"]["roll"]
            assert s["free_flight_frames"] == r["full"]["frames"]
            assert (
                r["full"]["frames"] - r["outside_peak"]["frames"]
                == r["peak"]["stop"] - r["peak"]["first"]
            )
        first = a["tracking_sensitivity"]["acro"]["roll"]
        assert first["full"]["rms_dps"] == 25.547
        assert first["outside_peak"]["rms_dps"] == 7.46
        assert first["peak"]["relative_s"] == pytest.approx(11.467, abs=0.001)
        assert first["peak"]["motor_limit_frames"] == 36
        second = b["tracking_sensitivity"]["acro"]["roll"]
        assert second["full"]["rms_dps"] == 7.313
        assert second["outside_peak"]["rms_dps"] == 7.218
        assert second["peak"]["motor_limit_frames"] == 0
