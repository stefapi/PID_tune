"""Guards and paired statistics for the guided comparison."""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from pid_tune.analysis import before_after as ab


def test_paired_medians_keep_the_same_support():
    a = ab.Sample(ab.GRID, 2, 70, 6, 3)
    b = ab.Sample(-ab.GRID, 4, 50, 5, 4)
    r = ab.aggregate(
        [(a, b), (replace(a, settled=None, rebound=6), replace(b, noise=None))]
    )
    assert r.count == 2
    assert r.metrics == ((4, 4), (None, None), (6, 5), (None, None))
    np.testing.assert_array_equal(r.curves[0], ab.GRID)
    with pytest.raises(ValueError, match="Aucun arrêt"):
        ab.aggregate([])


@pytest.mark.parametrize(
    ("keys", "uids", "confirmed", "message"),
    [
        (("a", "a"), ("m", "m"), True, "distinctes"),
        (("a", "b"), ("m", "n"), True, "Profils différents"),
        (("a", "b"), (None, "m"), False, "Confirmez"),
    ],
)
def test_machine_guard_before_reading_traces(
    monkeypatch, keys, uids, confirmed, message
):
    flights = [SimpleNamespace(key=k, uid=u) for k, u in zip(keys, uids, strict=True)]
    monkeypatch.setattr(ab, "live_flights", lambda cache, sessions: flights)
    with pytest.raises(ValueError, match=message):
        ab.compare(None, [], "roll", confirmed)
