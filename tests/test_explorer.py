"""T11. Display reduction must never change native samples or bridge interruptions."""

import csv

import numpy as np
import pyarrow as pa
import pytest

from pid_tune.analysis.explorer import Traces, catalogue


def make_traces(tmp_path, *, broken=False):
    size = 8200
    times = np.arange(size) * 500 + 1000000
    if broken:
        times[4500:] -= 2000
    gyro = np.zeros(size)
    gyro[23:25] = [103.5, -200.25]
    flags = [1] * size
    flags[19] = None
    data = pa.table(
        {
            "time": times,
            "gyroADC[0]": gyro,
            "setpoint[0]": np.ones(size),
            "axisP[0]": gyro,
            "axisI[0]": np.full(size, -2),
            "flightModeFlags": flags,
            "motor[0]": np.full(size, 300),
            "GPS_coord[0]": times,
            "=1+1": gyro,
        }
    )
    path = tmp_path / "log.arrow"
    with pa.ipc.new_file(str(path), data.schema) as writer:
        writer.write_table(data, max_chunksize=4096)
    session = {
        "frames": size,
        "fields": {
            k: {"unit": "deg/s" if k in ("gyroADC[0]", "setpoint[0]") else "raw"}
            for k in data.column_names
        },
        "interruptions": [{"frame": 4500}],
        "capabilities": {
            "conversions": {
                "motorPercent[0]": {
                    "unit": "%",
                    "source": "motor[0]",
                    "origin": 100,
                    "factor": 0.1,
                }
            }
        },
    }
    names = [
        "gyroADC[0]",
        "error[0]",
        "sumPI[0]",
        "flightModeFlags",
        "motorPercent[0]",
        "GPS_coord[0]",
        "=1+1",
        "missing",
    ]
    return Traces(path, session, names)


def test_native_extrema_and_gaps(tmp_path):
    traces = make_traces(tmp_path)
    assert "missing" not in traces.channels
    assert "sumPIDF[0]" not in catalogue(traces.session)
    assert traces.values["sumPI[0]"][23] == 101.5
    assert traces.values["error[0]"][23] == -102.5
    assert traces.values["motorPercent[0]"][23] == 20
    assert traces.closest(1000490) == 1
    for width in (1, 7, 500, 8200):
        first, last = traces.paths("gyroADC[0]", 0, 6000000, width)
        assert 23 in first and 24 in first and np.all(np.diff(first) > 0)
        assert first[-1] == 4499 and last[0] == 4500
        assert len(first) <= 2 * width + 2
    left, right = list(traces.paths("flightModeFlags", 1000000, 1100000, 5))
    assert left[-1] == 18 and right[0] == 20


def test_native_csv_selection_and_nulls(tmp_path):
    traces = make_traces(tmp_path)
    output = tmp_path / "vol.csv"
    assert traces.export(output, 1009000, 1012500) == 7
    with output.open(encoding="utf-8", newline="") as src:
        header, *rows = csv.reader(src)
    assert header[:3] == ["time [us]", "relative_time [us]", "gyroADC[0] [deg/s]"]
    assert header[-1] == "'=1+1 [raw]"
    assert not any("GPS" in name for name in header)
    assert rows[1][header.index("flightModeFlags [raw] held")] == ""
    assert rows[0][:2] == ["1009000", "9000"]
    assert rows[-1][:3] == ["1012000", "12000", "-200.25"]
    assert traces.export(output, 3047500, 3049000) == 3
    assert len(output.read_text().splitlines()) == 4


def test_export_abort_and_invalid_clock(tmp_path):
    traces = make_traces(tmp_path, broken=True)
    assert not traces.by_time
    assert traces.interval(4499, 4501) == (4499, 4501)
    output = tmp_path / "old.csv"
    output.write_text("before")
    checks = iter([False, True])
    with pytest.raises(InterruptedError):
        traces.export(output, 0, 8200, lambda: next(checks))
    assert output.read_text() == "before"
    assert len(list(tmp_path.iterdir())) == 2
    with pytest.raises(ValueError):
        traces.export(output, 1, 1)
    with pytest.raises(ValueError):
        traces.export(tmp_path / "log.bbl", 0, 200)
