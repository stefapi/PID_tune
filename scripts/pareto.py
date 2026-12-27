"""Finite multi-objective PID search on paired worst-case changes. Research only."""

from dataclasses import dataclass

import numpy as np
from propulsion import replay

# Each criterion is maximised. Overshoot and residual error use percentage points.
OBJECTIVES = ("tracking", "acro", "band", "rise", "overshoot", "tail", "noise", "dterm")
BUDGET = np.array([2.0, 2.0, 2.0, 2.0, 1.0, 1.0, 2.0, 2.0])


def front(values, admissible):
    """Exact Pareto set, retaining ties. Ignore invalid and infeasible competitors."""
    x = np.asarray(values, float)
    if x.ndim != 2 or len(admissible) != len(x):
        raise ValueError("invalid objectives")
    valid = np.asarray(admissible, bool) & np.isfinite(x).all(axis=1)
    result = valid.copy()
    for i in np.flatnonzero(valid):
        result[i] = not np.any(valid & (x >= x[i]).all(1) & (x > x[i]).any(1))
    return result


def grouped(values):
    """Three worst normalised gains: tracking, step response, noise and D effort."""
    x = values / BUDGET
    return np.column_stack([x[:, :3].min(1), x[:, 3:6].min(1), x[:, 6:].min(1)])


def utilities(values):
    x = values / BUDGET
    # A bounded utility keeps a single large gain from hiding losses elsewhere.
    return {
        "balanced": np.clip(x, -1, 1).mean(1),
        "tracking": x[:, :2].min(1),
        "quiet": x[:, 6:].min(1),
    }


def representatives(values, mask):
    """Predeclare preferences before seeing any test gestures. Index 0 is unchanged."""
    allowed = mask & (values >= -BUDGET).all(1)

    def pick(metric):
        best = int(np.argmax(np.where(allowed, metric, -np.inf)))
        return best if allowed[best] and metric[best] > 0 else 0

    return {name: pick(metric) for name, metric in utilities(values).items()}


def step_metrics(response, rate):
    """Time to 90%, positive peak excess and late RMS error for a unit step."""
    reached = response >= 0.9
    k = reached.argmax(axis=1)
    row = np.arange(len(k))
    prev = response[row, np.maximum(k - 1, 0)]
    jump = response[row, k] - prev
    fraction = np.divide(0.9 - prev, jump, out=np.zeros_like(prev), where=jump > 0)
    rise = np.where(reached.any(1) & (k > 0), (k - 1 + fraction) * 1000 / rate, np.nan)
    peak = 100 * np.maximum(response.max(axis=1) - 1, 0)
    tail = 100 * np.sqrt(np.mean((response[:, round(0.1 * rate) :] - 1) ** 2, axis=1))
    return rise, peak, tail


def noise_gain(model, scales):
    """RMS transfer of additive gyro noise to PID effort for flat 30-60 Hz noise."""
    hz = np.arange(30.0, 61.0)
    plant, _ = model.transfer(hz)
    q = np.exp(-2j * np.pi * hz / model.rate)
    derivative = model.rate * (1 - q)
    lowpass = np.prod([a / (1 - (1 - a) * q) for a in model.alphas], axis=0)
    p, i, d = (scales * model.pid).T[:, :, None]
    feedback = p + i / derivative + d * derivative * lowpass
    return np.sqrt(np.mean(abs(feedback / (1 + plant * feedback)) ** 2, axis=1))


def reduction(x):
    return 100 * (
        1
        - np.divide(x, x[..., 0:1], out=np.full_like(x, np.nan), where=x[..., 0:1] > 0)
    )


def dynamics(model, scales):
    b = np.zeros((14, 1, round(0.5 * model.rate)))
    b[0] = 1
    b[6:10] = 50
    y, clip, _ = replay(model, b, scales)
    rise, peak, tail = step_metrics(y[:, 0], model.rate)
    metrics = np.column_stack(
        [
            reduction(rise),
            peak[0] - peak,
            tail[0] - tail,
            reduction(noise_gain(model, scales)),
        ]
    )
    metrics[clip.any((1, 2))] = np.nan
    return metrics


@dataclass(frozen=True)
class Search:
    values: np.ndarray
    feasible: np.ndarray
    pareto: np.ndarray
    compact: np.ndarray
    choices: dict[str, int]
    clip: np.ndarray


def search(trials, scales):
    if not trials or not np.all(scales[0] == 1):
        raise ValueError("missing baseline")
    values = []
    clipping = []
    for t in trials:
        dynamic = np.minimum.reduce([dynamics(m, scales) for m in t.models])
        d = reduction(t.scores.effort).min(0)
        values.append(
            np.column_stack([t.temporal, t.spectral, t.injection, dynamic, d])
        )
        clipping.append(100 * (t.scores.clip - t.scores.clip[:, 0:1]).max(0))
    x = np.minimum.reduce(values)
    feasible = np.logical_and.reduce([t.admissible for t in trials]) & np.isfinite(
        x
    ).all(1)
    if not feasible[0]:
        feasible[:] = False
    mask = front(x, feasible)
    return Search(
        x,
        feasible,
        mask,
        front(grouped(x), mask),
        representatives(x, mask),
        np.maximum.reduce(clipping),
    )
