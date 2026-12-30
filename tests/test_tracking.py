"""Duration-weighted PID tracking, independent of the Qt shell."""

import math

import pyarrow as pa
import pytest

from pid_tune.analysis.capabilities import capabilities
from pid_tune.analysis.explorer import Traces
from pid_tune.analysis.navigation import Selection
from pid_tune.analysis.tracking import Filters, tracking


def fixture(
    tmp_path,
    time,
    target,
    gyro,
    *,
    gas=None,
    free=None,
    cuts=(),
    bounds=None,
    unit="deg/s",
):
    table = pa.table(
        {
            "time": time,
            "setpoint[0]": target,
            "gyroADC[0]": gyro,
            "setpoint[1]": [-v for v in target],
            "gyroADC[1]": [-v if v is not None else None for v in gyro],
            **({"setpoint[3]": gas} if gas is not None else {}),
        }
    )
    path = tmp_path / "test.arrow"
    with pa.ipc.new_file(str(path), table.schema) as writer:
        writer.write_table(table, max_chunksize=2)
    session = {
        "file": "test.bbl",
        "sha256": "a" * 64,
        "index": 1,
        "offset": 0,
        "arrow": path.name,
        "frames": len(time),
        "warnings": [],
        "chirp": None,
        "free_flight_ranges": free if free is not None else [[0, len(time)]],
        "interruptions": [{"frame": i} for i in cuts],
        "fields": {
            k: {"unit": "%" if k == "setpoint[3]" else unit} for k in table.column_names
        },
    }
    settings = {"motorOutput": {"value": None}, "motor_poles": {"value": None}}
    session["capabilities"] = capabilities(session, settings, "2025.12.x")
    traces = Traces(path, session, [])
    start, end = bounds or (int(traces.x[0]), int(traces.x[-1]) + 1)
    reference = Selection(
        start, end, (), 0, "PID tracking", ("setpoint[0]", "gyroADC[0]")
    ).encode(traces)
    return session, reference


def test_irregular_clock_and_mirror(tmp_path):
    session, ref = fixture(tmp_path, [100, 110, 120, 200], [100] * 4, [0, 100, 98, 96])
    result = tracking(tmp_path, session, ref)
    roll, pitch, yaw = result.axes
    assert result.free_us == 100
    # Trapezoidal weights: 5, 10, 45, 40 us. The 100 °/s error has only 5% mass.
    for axis, sign in ((roll, 1), (pitch, -1)):
        m = axis.metrics
        assert m.duration_us == 100 and m.frames == 4 and m.runs == 1
        assert m.rms == pytest.approx(math.sqrt((5 * 100**2 + 45 * 4 + 40 * 16) / 100))
        assert m.mean == pytest.approx(sign * 7.5)
        assert m.median_abs == 2 and m.p95_abs == 4
        assert (m.peak_error, m.peak_frame, m.peak_us) == (sign * 100, 0, 100)
    assert yaw.metrics is None and "missing:setpoint[2]" in yaw.blockers


def test_selection_cuts_modes_and_nulls(tmp_path):
    session, ref = fixture(
        tmp_path,
        list(range(0, 12000, 1000)),
        [10] * 12,
        [999, 9, 8, 7, 6, 999, None, 5, 4, 3, 2, 999],
        bounds=(1000, 11000),
        free=[[0, 3], [3, 5], [6, 12]],
        cuts=[9],
    )
    m = tracking(tmp_path, session, ref).axes[0].metrics
    # Only pairs 1-2, 3-4, 7-8, 9-10 survive.
    assert (m.frames, m.runs, m.duration_us) == (8, 4, 4000)
    assert m.mean == 4.5 and m.peak_frame == 10 and m.peak_error == 8


def test_combined_filters_do_not_join_isolated_samples(tmp_path):
    session, ref = fixture(
        tmp_path,
        list(range(9)),
        [150, 160, 160, 170, 170, -150, -150, 0, 0],
        [140, 150, 0, 140, 140, -130, -130, 20, 20],
        gas=[20, 40, 41, 20, 20, 30, 30, 30, 30],
    )

    def measure(direction):
        return tracking(tmp_path, session, ref, Filters(150, 160, (20, 40), direction))

    positive, negative, _ = measure("positive").axes
    assert positive.metrics.mean == 10 and positive.metrics.duration_us == 1
    assert negative.metrics.mean == 20 and negative.metrics.peak_frame == 5
    assert measure("zero").axes[0].blockers == ("filtered",)
    assert (
        tracking(tmp_path, session, ref, Filters(direction="zero")).axes[0].metrics.mean
        == -20
    )
    assert (
        tracking(tmp_path, session, ref, Filters(throttle=(41, 41))).axes[0].metrics
        is None
    )


def test_no_extrapolation_or_unqualified_scale(tmp_path):
    for options, reason in [
        ({"free": []}, "no_free_interval"),
        ({"bounds": (0, 1)}, "too_short"),
        ({"unit": "raw"}, "unknown_scale:setpoint[0]"),
        ({"cuts": [1, 2]}, "no_free_interval"),
    ]:
        session, ref = fixture(tmp_path, [0, 1, 2], [1] * 3, [0] * 3, **options)
        axis = tracking(tmp_path, session, ref).axes[0]
        assert axis.metrics is None and reason in axis.blockers
    session, ref = fixture(tmp_path, [0, 1, 2], [1] * 3, [0, None, 1])
    assert tracking(tmp_path, session, ref).axes[0].blockers == ("missing_samples",)
    assert tracking(tmp_path, session, ref, Filters(throttle=(20, 40))).axes[
        0
    ].blockers == ("missing_throttle",)
    session, ref = fixture(tmp_path, [0, 1, 1], [1] * 3, [0] * 3)
    assert tracking(tmp_path, session, ref).axes[0].blockers == ("invalid_clock",)
    with pytest.raises(ValueError):
        tracking(tmp_path, dict(session, offset=123), ref)
    with pytest.raises(InterruptedError):
        tracking(tmp_path, session, ref, cancelled=lambda: True)


@pytest.mark.parametrize(
    "options",
    [
        {"direction": "left"},
        {"amplitude_min": -1},
        {"amplitude_min": 10, "amplitude_max": 9},
        {"throttle": (50, 49)},
        {"throttle": (-1, 101)},
    ],
)
def test_invalid_filters(options):
    with pytest.raises(ValueError):
        Filters(**options)


def test_peak_trace_native_time_and_continuous_filters(tmp_path):
    time = list(range(0, 500000, 1000))
    gyro = [0] * 500
    gyro[240] = -400
    target = [20] * 500
    target[250] = 0
    session, ref = fixture(
        tmp_path, time, target, gyro, bounds=(90000, 450000), cuts=[220]
    )
    axis = tracking(tmp_path, session, ref, Filters(amplitude_min=1)).axes[0]
    trace = axis.trace
    assert trace.first == 220
    assert list(trace.time_ms) == list(range(-20, 10))
    assert trace.target[20] - trace.gyro[20] == axis.metrics.peak_error
    assert trace.gyro.base is None and trace.target.base is None
    session["interruptions"] = []
    trace = tracking(tmp_path, session, ref).axes[0].trace
    assert trace.first == 140
    assert list(trace.time_ms) == list(range(-100, 101))
