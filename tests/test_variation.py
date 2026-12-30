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
