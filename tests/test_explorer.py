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
    output = tmp_path / "flight.csv"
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


def test_derived_channels_and_export_across_cuts(tmp_path):
    data = pa.table(
        {
            "time": [1000, 1500, 2000, 4500, 5500],
            "gyroADC[0]": [1, 3, 2, 100, 95],
            "axisP[0]": [0, -3, 1, 1, 1],
            "axisD[0]": [0, 1, -1, 2, 1],
            "motor[0]": [100, 300, 900, 1100, 1200],
            "motor[1]": [400, 800, 400, 200, 600],
            "vbatLatest": [20] * 5,
            "amperageLatest": [2, 3, None, 4, 0],
        }
    )
    path = tmp_path / "derived.arrow"
    with pa.ipc.new_file(str(path), data.schema) as writer:
        writer.write_table(data, max_chunksize=2)
    units = {"gyroADC[0]": "deg/s", "vbatLatest": "V", "amperageLatest": "A"}
    session = {
        "frames": 5,
        "fields": {k: {"unit": units.get(k, "raw")} for k in data.column_names},
        "interruptions": [{"frame": 3}],
        "capabilities": {
            "clock_valid": True,
            "conversions": {
                f"motorPercent[{i}]": {
                    "source": f"motor[{i}]",
                    "unit": "%",
                    "origin": 100,
                    "factor": 0.1,
                }
                for i in range(2)
            },
        },
    }
    names = [
        "weightP[0]",
        "weightD[0]",
        "acceleration[0]",
        "motorMin",
        "motorMax",
        "motorDelta[0,1]",
        "motorMargin",
        "power",
    ]
    traces = Traces(path, session, names)
    values = traces.values
    np.testing.assert_allclose(values["weightP[0]"], [np.nan, 75, 50, 100 / 3, 50])
    np.testing.assert_allclose(values["weightD[0]"], [np.nan, 25, 50, 200 / 3, 50])
    np.testing.assert_allclose(
        values["acceleration[0]"], [np.nan, 4000, -2000, np.nan, -5000]
    )
    np.testing.assert_allclose(values["motorMin"], [100, 300, 400, 200, 600])
    np.testing.assert_allclose(values["motorMax"], [400, 800, 900, 1100, 1200])
    np.testing.assert_allclose(values["motorDelta[0,1]"], [-300, -500, 500, 900, 600])
    np.testing.assert_allclose(values["motorMargin"], [0, 20, 20, 0, -10])
    np.testing.assert_allclose(values["power"], [40, 60, np.nan, 80, 0])
    target = tmp_path / "derived.csv"
    traces.export(target, 2000, 5501)
    with target.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["power [W]"] == ""
    assert rows[0]["acceleration[0] [deg/s²]"] == "-2000.0"
    assert rows[1]["acceleration[0] [deg/s²]"] == ""
    assert rows[1]["motorDelta[0,1] [raw]"] == "900"
    session["fields"]["vbatLatest"]["unit"] = "raw"
    assert "power" not in catalogue(session)
    session["fields"]["vbatLatest"]["unit"] = "V"
    session["capabilities"]["conversions"].pop("motorPercent[1]")
    session["capabilities"]["clock_valid"] = False
    assert not {"power", "acceleration[0]", "motorMargin"}.intersection(
        catalogue(session)
    )


@pytest.mark.parametrize("broken", [False, True])
def test_reference_checks_native_anchors_and_missing_values(tmp_path, broken):
    import json

    from pid_tune.analysis.navigation import Selection, missing_ranges

    data = make_traces(tmp_path, broken=broken)
    data.session.update(file="vol.bbl", sha256="a" * 64, index=2, offset=25)
    ref = Selection(
        int(data.x[10]), int(data.x[5000]) + 1, (19, 4500), 2, "Radio", ("gyroADC[0]",)
    )
    text = ref.encode(data)
    obj = json.loads(text)
    assert obj["unit"] == ("frame" if broken else "us")
    data.session["file"] = "renamed.bbl"
    assert Selection.decode(text, data) == ref
    for changes in (
        {"sha256": "b" * 64},
        {"offset": 0},
        {"session": 1},
        {"end": ref.start},
        {"version": 2},
        {"pins": [-1]},
        {"pins": [8200]},
        {"axis": False},
        {"signals": []},
        {"anchors": []},
        {"unit": "ms"},
    ):
        with pytest.raises(ValueError):
            Selection.decode(json.dumps(obj | changes), data)
    for invalid in ("not json", "[]", "{}", "[" * 10000):
        with pytest.raises(ValueError):
            Selection.decode(invalid, data)
    assert missing_ranges(data, "flightModeFlags", ref.start, ref.end).tolist() == [
        [19, 20]
    ]
    assert missing_ranges(data, "gyroADC[0]", ref.start, ref.end).size == 0
    data.time[4500] += 1
    with pytest.raises(ValueError):
        Selection.decode(text, data)


def test_channel_cadence_ignores_interruptions_and_missing_pairs(tmp_path):
    from pid_tune.analysis.navigation import channel_hz

    data = make_traces(tmp_path)
    data.time[4500:] += 200000
    data.values["gyroADC[0]"][4502] = np.nan
    data.time[4502] += 250
    start, end = int(data.x[4498]), int(data.x[4506])
    assert channel_hz(data, "gyroADC[0]", start, end) == 2000
    assert channel_hz(data, "gyroADC[0]", int(data.x[4499]), int(data.x[4501])) is None
    assert channel_hz(data, "flightModeFlags", start, end) is None


def test_pixel_envelopes_match_native_samples_with_jitter_and_gaps(tmp_path):
    traces = make_traces(tmp_path)
    rng = np.random.default_rng(42)
    traces.x = np.cumsum(rng.integers(1, 800, len(traces.x))) + 4_000_000_000
    traces.cuts = np.array([17, 18, 19, 45, 375, 4100, 4150, 7890])
    name = "gyroADC[0]"
    y = rng.integers(-20, 21, len(traces.x)).astype(float)
    y[[12, 21, 22, 374, 4098, 6190]] = np.nan
    traces.values[name] = y
    start, end = int(traces.x[10]) - 1, int(traces.x[-2])
    for width in [1, 3, 121, 980, 5000]:
        paths = list(traces.paths(name, start, end, width))
        # Independent brute-force reference. A gap can split one pixel into
        # several paths, each of which needs its own ordered extrema.
        runs: list[list[int]] = []
        for i, x in enumerate(traces.x):
            if start <= x < end and np.isfinite(y[i]):
                if not runs or runs[-1][-1] + 1 != i or i in traces.cuts:
                    runs.append([])
                runs[-1].append(i)
        for indices, run in zip(paths, runs, strict=True):
            assert indices[0] == run[0] and indices[-1] == run[-1]
            assert np.all(np.diff(indices) > 0) and set(indices) <= set(run)
            pixels: dict[int, list[int]] = {}
            for i in run:
                pixels.setdefault(
                    (int(traces.x[i]) - start) * width // (end - start), []
                ).append(i)
            mandatory = {
                op(bucket, key=y.__getitem__)
                for bucket in pixels.values()
                for op in (min, max)
            }
            assert mandatory <= set(indices)


def test_late_null_and_inconsistent_cache_size(tmp_path):
    path = tmp_path / "late.arrow"
    table = pa.table({"time": range(9), "stateFlags": [2, 1, 3, 4, None, 6, 7, 8, 9]})
    with pa.ipc.new_file(str(path), table.schema) as writer:
        writer.write_table(table, max_chunksize=3)
    session = {
        "fields": {"stateFlags": {"unit": "raw"}},
        "capabilities": {"conversions": {}},
        "interruptions": [],
        "frames": 9,
    }
    traces = Traces(path, session, ["stateFlags"])
    np.testing.assert_array_equal(
        traces.values["stateFlags"], [2, 1, 3, 4, np.nan, 6, 7, 8, 9]
    )
    for size in (8, 10):
        with pytest.raises(ValueError, match="frames inconsistent"):
            Traces(path, dict(session, frames=size), ["stateFlags"])
