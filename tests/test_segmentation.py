"""Flight boundaries must be reproducible across Arrow batch sizes."""

import pyarrow as pa
import pytest

from pid_tune.analysis.timeline import timeline
from pid_tune.blackbox.headers import Session


def analyze(flags, *, version="2025.12.0", stride="1", events=None, **columns):
    session = Session(
        0,
        0,
        {
            "Firmware revision": f"Betaflight {version}",
            "I interval": "8",
            "P interval": stride,
            "debug_mode": "97",
        },
        0,
    )
    data = pa.table(
        {
            "flightModeFlags": flags,
            "time": list(range(len(flags))),
            "loopIteration": list(range(len(flags))),
            **columns,
        }
    )
    result = timeline(data, session, events=events)
    for size in (1, 2, 3):
        split = pa.Table.from_batches(data.to_batches(max_chunksize=size))
        assert timeline(split, session, events=events) == result
    return result


def test_only_armed_acro_with_good_rx_and_no_mode_change():
    result = analyze(
        [None, 0, 1, 1, 3, 5, 7, 9, 1, 1, 1, 1, 1 | (1 << 23)],
        failsafePhase=[0] * 8 + [1, 0, 0, 0, 0],
        rxSignalReceived=[1] * 9 + [0, 1, 1, 1],
        rxFlightChannelsValid=[1] * 10 + [None, 1, 1],
    )
    assert result["free_flight_ranges"] == [[2, 4], [11, 12], [12, 13]]
    assert result["free_flight_frames"] == 4
    assert [s["excluded"] for s in result["flight_segments"]] == [
        "unknown_state",
        "disarmed",
        None,
        "angle",
        "horizon",
        "ambiguous",
        "assisted",
        "failsafe_or_rx",
        None,
        None,
    ]


@pytest.mark.parametrize("debug", [{}, {"debug[0]": [0, 1, 2, 0]}])
def test_requested_chirp_is_excluded_even_without_phase_excursion(debug):
    result = analyze([1, 65, 65, 1], **debug)
    assert result["chirp_debug_configured"] is True
    assert result["chirp"] == ([] if debug else None)
    assert "unconfirmed_chirp" in result["warnings"]
    assert result["flight_segments"][1]["chirp_confirmed"] is (False if debug else None)
    assert result["free_flight_ranges"] == [[0, 1], [3, 4]]


def test_firmware_dependent_bits_and_unsupported_firmware():
    old = analyze([1, 65, 1], version="3.1.5")
    assert old["chirp_supported_by_family"] is False
    assert old["flight_segments"][1]["excluded"] == "assisted"
    assert old["flight_segments"][1]["chirp_requested"] is False
    assert analyze([1, 17, 1], version="3.1.7")["free_flight_frames"] == 3
    unknown = analyze([1, 1], version="4.5.0")
    assert unknown["chirp_supported_by_family"] is None
    assert unknown["free_flight_ranges"] == []


def test_events_override_stale_slow_flags():
    events = [
        {"type": 30, "frame": 1, "data": {"new_flags": 3, "old_flags": 1}},
        {"type": 15, "frame": 4, "data": {"reason": 1}},
    ]
    result = analyze([1, 1, 3, 1, 1, 0, 1], events=events)
    assert result["flight_segments"][1]["mode"] == "unknown"
    assert result["free_flight_ranges"] == [[0, 1], [3, 4], [6, 7]]
    assert result["armed_ranges"] == [[0, 1], [2, 4], [6, 7]]


def test_resumption_counter_reset_and_lost_frames_are_distinct():
    events = [{"type": 14, "frame": f} for f in (0, 3)]
    result = analyze(
        [1] * 8, stride="2", loopIteration=[0, 2, 8, 32, 34, 34, 0, 2], events=events
    )
    assert (
        result["logging_pauses"]
        == result["duplicate_loops"]
        == result["loop_counter_returns"]
        == 1
    )
    assert result["missing_frames"] == 2
    assert [i["reasons"] for i in result["interruptions"]] == [
        ["missing_frames"],
        ["logging_resume"],
        ["duplicate_counter"],
        ["counter_return"],
    ]
    assert result["free_flight_ranges"] == [[0, 2], [2, 3], [3, 5], [5, 6], [6, 8]]


def test_fractional_sampling_restarts_at_intra_and_time_gap_is_not_loss():
    result = analyze(
        [1] * 8,
        stride="2/3",
        loopIteration=[0, 2, 3, 5, 6, 8, 10, 11],
        time=[0, 1, 2, 3, 4, 50, 51, 52],
    )
    assert result["missing_frames"] == 0
    assert result["interruptions"][0]["reasons"] == ["time_gap"]
    assert result["free_flight_ranges"] == [[0, 5], [5, 8]]
    assert (
        analyze([1] * 4, stride="1/8", loopIteration=[0, 8, 24, 32])["missing_frames"]
        == 1
    )
    assert (
        "unexpected_counter"
        in analyze([1, 1], stride="2", loopIteration=[0, 3])["warnings"]
    )


def test_invalid_clock_blocks_ordinary_analysis():
    result = analyze([1] * 4, time=[2, 3, 1, 2])
    assert result["counter_returns"] == 1
    assert result["loop_counter_returns"] == 0
    assert result["free_flight_ranges"] == []
    assert all(s["excluded"] == "invalid_clock" for s in result["flight_segments"])
