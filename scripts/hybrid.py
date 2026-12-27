"""Research-only joint search on temporal replays and closed-loop frequency responses."""

from dataclasses import dataclass

import numpy as np
from differential import Loop, family, identify, medoid_index, regularize, spectra


def training_loops(record):
    # The full-flight V8 rotations would expose V7 validation and test gestures.
    mask = record.groups % 5 < 3
    hz, fft = spectra(record.blocks[:, mask], record.fit.baseline.model.rate)
    models = regularize(identify(fft, record.groups[mask]), family(hz))
    return hz, models.folds


def improvement(h, delta):
    norm = np.linalg.norm(1 - h)
    if not np.isfinite(delta).all() or not np.isfinite(norm) or norm <= 1e-12:
        return np.nan
    return 100 * (1 - np.linalg.norm(1 - h - delta) / norm)


@dataclass(frozen=True)
class Forecast:
    gains: np.ndarray
    center: int | None
    changes: np.ndarray

    @property
    def worst(self):
        return float(self.gains.min())

    @property
    def consensus(self):
        return self.gains[self.center] if self.center is not None else np.nan


def forecast(loops, scale):
    changes = np.stack([m.variation(scale) for m in loops])
    gains = np.array(
        [improvement(m.injection, z) for m, z in zip(loops, changes, strict=True)]
    )
    return Forecast(gains, medoid_index(changes), changes)


def choose(scores, forecasts, extra=None):
    """Maximise the smallest relative tracking improvement. Zero means keep."""
    temporal = scores.gains().min(0)
    spectral = np.array([f.worst for f in forecasts])
    if temporal.shape != spectral.shape:
        raise ValueError("candidate mismatch")
    floor = np.minimum(temporal, spectral)
    if extra is not None:
        floor = np.minimum(floor, [f.worst for f in extra])
    allowed = scores.admissible().all(0) & np.isfinite(floor) & (floor >= 0.1)
    allowed[0] = False
    if not allowed.any():
        return 0
    return max(
        np.flatnonzero(allowed),
        key=lambda j: (floor[j], forecasts[j].consensus, temporal[j]),
    )


def gestures(record, fold):
    selected = (record.groups % 5 == fold) & record.active()
    _, fft = spectra(record.blocks[:, selected], record.fit.baseline.model.rate)
    return fft[0], fft[5]


def acro_gain(loop, scale, r, f):
    """Spectral tracking with the recorded RC feedforward held fixed."""
    p, i, d = np.asarray(scale) - 1
    dc = p * loop.p + i * loop.i
    feedback = dc + d * loop.d
    denominator = 1 + loop.gain * feedback
    if not np.isfinite(denominator).all() or np.any(abs(denominator) < 0.1):
        return np.nan
    y = loop.injection * r + loop.gain * f
    change = loop.gain * (dc * r - feedback * y) / denominator
    error = r - y
    norm = np.linalg.norm(error)
    return 100 * (1 - np.linalg.norm(error - change) / norm) if norm > 1e-12 else np.nan


def acro_forecast(loops, scale, signals, band):
    gains = np.array([acro_gain(loop, scale, *signals) for loop in loops])
    return Forecast(gains, band.center, band.changes)


def anchored(loops, h):
    """Reuse the Acro controller estimates but anchor the initial response to a sweep."""
    valid = np.isfinite(h)
    if not valid.any():
        raise ValueError("no reference")
    result = []
    for loop in loops:
        p, i = loop.p[valid], loop.i[valid]
        if np.any(abs(p + i) < 1e-12):
            raise ValueError("singular PI response")
        result.append(
            Loop(p, i, loop.d[valid], h[valid] / (p + i), loop.coherence[valid])
        )
    return result
