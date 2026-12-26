from dataclasses import replace

import numpy as np
import pytest

from pid_tune.analysis.bode import bode
from pid_tune.analysis.confrontation import Conditions, Free, compare
from pid_tune.analysis.response import reconstruct, welch
from pid_tune.analysis.tracking import AxisResult

OFF = Conditions(None, None, None, 0.0)


def curve(step, missing=(), gain=1.0):
    f = np.arange(0, 121, step, dtype=float)
    h = gain * (1 + 1j * f * 0.01)
    return bode(
        f, h, np.ones(len(f)), np.where(np.isin(f, missing), "low_coherence", "")
    )


def test_complex_interpolation_on_coarser_grid_does_not_bridge_gap():
    ref = curve(2, [6, 18])
    free = Free(curve(5, [15], 1 + 0.2j), 25, OFF, 0)
    r = compare(ref, free, [OFF, OFF])
    assert np.array_equal(r.frequency, np.arange(5, 101, 5))
    assert r.reference_reason[0] == "low_coherence"
    assert r.free_reason[2] == "low_coherence"
    assert np.array_equal(r.frequency[~r.common], [5, 15])
    assert np.isnan(r.delta[~r.common]).all()
    np.testing.assert_allclose(r.delta[r.common], 0.2j)
    assert r.median_pct == pytest.approx(20)
    reversed_grid = compare(free.curve, replace(free, curve=ref), [OFF, OFF])
    assert np.array_equal(r.common, reversed_grid.common)


def test_blocked_intersections_keep_observations_without_delta():
    ref = curve(5)
    free = Free(ref, 12, OFF, 0)
    for variant, context, reason in [
        (free, [OFF], "repetitions"),
        (replace(free, weight=80), [OFF, OFF], "feedforward"),
        (free, [OFF, replace(OFF, f_peak=1)], "feedforward"),
        (replace(free, weight=None), [OFF, OFF], "unknown_f"),
        (free, [OFF, replace(OFF, f_peak=None)], "unknown_f"),
    ]:
        r = compare(ref, variant, context)
        assert r.blocker == reason and r.common.all()
        assert r.median_pct is None and np.isnan(r.delta).all()
    for other in (curve(5, np.arange(5, 101, 5)), curve(5, gain=1e-9)):
        r = compare(other, free, [OFF, OFF])
        assert r.blocker == "disjoint" and not r.common.any()
        assert r.median_pct is None and np.isfinite(r.free).all()


def test_low_coherence_is_only_an_observation():
    x, y = np.random.default_rng(505).normal(size=(2, 30000))
    s = welch(np.arange(len(x)) * 500, x, y, np.ones(len(x) - 1, bool), 2000)
    axis = AxisResult("roll", None, response=reconstruct(s))
    facts = axis.frequency_facts
    assert facts.windows == len(s.starts) and not facts.bands
    assert facts.exclusions == ((s.frequency[1], s.frequency[-1], "low_coherence"),)
    assert facts.input_floor > 0 and facts.wiener_refusal
    assert not axis.evidence and not axis.response.step
    assert AxisResult("pitch", None).frequency_facts is None
