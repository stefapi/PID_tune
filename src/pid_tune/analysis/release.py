"""Descriptive timing of the pilot's return to neutral, relative to stop detection."""

from dataclasses import dataclass

import numpy as np

from .witness_inputs import GRID_US
from .witnesses import Stop


@dataclass(frozen=True)
class Release:
    half_ms: float | None = None
    duration_ms: float | None = None


def release(stop: Stop) -> Release:
    """Measure unique downward crossings after the peak, without extrapolation."""
    if not stop.inputs.series or not np.isfinite(stop.peak) or stop.peak <= 0:
        return Release()
    # The primary command already has the maneuver direction factored out.
    y = np.asarray(stop.inputs.series[0], dtype=float)
    if y.shape != GRID_US.shape or not np.isfinite(y).all():
        return Release()
    peak = int(y.argmax())

    def crossing(fraction):
        level = fraction * stop.peak
        after = y[peak:]
        hits = np.flatnonzero((after[:-1] > level) & (after[1:] <= level))
        if len(hits) != 1 or after[-1] > level:
            return None
        i = peak + int(hits[0])
        part = (y[i] - level) / (y[i] - y[i + 1])
        return float((GRID_US[i] + part * (GRID_US[i + 1] - GRID_US[i])) / 1000)

    high, mid, low = (crossing(f) for f in (0.8, 0.5, 0.2))
    duration = None
    if high is not None and mid is not None and low is not None and high < mid < low:
        duration = low - high
    return Release(mid, duration)
