"""A common stop is not a new independent file."""

from dataclasses import replace

import pytest

from pid_tune.advisor.variation import summarize_files
from pid_tune.analysis.trends import Summary

ACTIVE = ("reference", 0)


def test_one_vote_per_other_file():
    paired = {
        ACTIVE: Summary(10, (100,)),
        ("b", 0): Summary(10, (1,)),
        ("b", 1): Summary(10, (3,)),
        ("c", 0): Summary(10, (8,)),
    }
    files, (spread,) = summarize_files(ACTIVE, paired)
    assert files == spread.estimate.count == 2
    assert spread.extent == (2, 8)
    assert spread.estimate.median == 5
    assert spread.estimate.bounds is None


def test_file_intervals_depend_on_independent_units_not_stops():
    paired = {ACTIVE: Summary(100, (999, 0))}
    for i in range(7):
        paired[str(i), 0] = Summary(100, (i, 1))
    paired["6", 1] = paired["6", 0]
    assert summarize_files(ACTIVE, paired)[1][0].estimate.bounds is None
    paired["7", 0] = Summary(100, (7, 1))
    files, (varying, fixed) = summarize_files(ACTIVE, paired)
    assert files == 8 and varying.estimate.median == 3.5
    assert varying.estimate.bounds == (1, 6)
    assert fixed.estimate.bounds is None
    assert summarize_files(ACTIVE, dict(reversed(paired.items()))) == (
        files,
        (varying, fixed),
    )


@pytest.mark.parametrize("missing", [None, float("nan")])
def test_censored_session_keeps_other_metrics(missing):
    paired = {
        ACTIVE: Summary(2, (1, 2)),
        ("b", 0): Summary(2, (2, 3)),
        ("b", 1): Summary(2, (4, missing)),
    }
    files, (valid, censored) = summarize_files(ACTIVE, paired)
    assert files == 1 and valid.estimate.median == 3 and valid.extent is None
    assert censored.estimate.median is None
    paired["b", 1] = replace(paired["b", 1], count=0)
    assert all(v.estimate.median is None for v in summarize_files(ACTIVE, paired)[1])


def test_gap_is_measured_after_grouping_sessions_and_before_taking_median():
    paired = {
        ACTIVE: Summary(4, (10,)),
        ("b", 0): Summary(4, (0,)),
        ("b", 1): Summary(4, (16,)),
        ("c", 0): Summary(4, (12,)),
    }
    _, (s,) = summarize_files(ACTIVE, paired)
    assert s.estimate.median == 10
    assert s.deviation.median == 2
    assert s.deviation.count == 2
    assert s.threshold(3) is None


def test_planning_limit_is_conditional_on_the_anchor_and_never_uses_tied_bounds():
    paired = {ACTIVE: Summary(4, (20, 20))}
    for i in range(8):
        paired[str(i), 0] = Summary(4, (20 - i, 19 if i % 2 else 21))
    _, (spread, tied) = summarize_files(ACTIVE, paired)
    assert spread.deviation.bounds == (1, 6)
    assert spread.threshold(0) == spread.threshold(4) == 6
    assert spread.threshold(8) == 8
    assert tied.estimate.bounds is not None
    assert tied.deviation.median == 1 and tied.threshold(5) is None
    for invalid in (-1, float("inf"), float("nan")):
        with pytest.raises(ValueError):
            spread.threshold(invalid)
    paired["7", 0] = Summary(4, (None, 21))
    assert summarize_files(ACTIVE, paired)[1][0].threshold(1) is None
