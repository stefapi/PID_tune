"""V18. Explicit preferences and flight-balanced calibration for simulated outcomes."""

from dataclasses import dataclass, replace

import numpy as np
from differential import spectra
from fusion import anchored, changes, combined
from multiflight import compatible
from pareto import dynamics
from robust import assess, grid

# injection, pilot, disturbance, rise time, overshoot, late error
WEIGHTS = {
    "precision": (0.30, 0.45, 0.10, 0.05, 0.05, 0.05),
    "response": (0.10, 0.25, 0.05, 0.50, 0.05, 0.05),
    "damping": (0.05, 0.10, 0.25, 0.05, 0.30, 0.25),
    "balanced": (0.20, 0.25, 0.20, 0.15, 0.10, 0.10),
}
LIMITS = np.array([2.0, 2.0, 2.0, 2.0, 1.0, 1.0])


def style(blocks, rate):
    """Smooth intensity from the upper decile of setpoint slew over 20 ms."""
    step = max(1, round(0.020 * rate))
    r = blocks[0]
    if not len(r):
        raise ValueError("no gestures")
    slew = np.sqrt(np.mean(((r[:, step:] - r[:, :-step]) * rate / step) ** 2, axis=1))
    q = np.quantile(slew, 0.9)
    return float(q / (q + 300.0))


def preferences(activity):
    if not 0 <= activity <= 1:
        raise ValueError("invalid activity")
    auto = (1 - activity) * np.array(WEIGHTS["precision"]) + activity * np.array(
        WEIGHTS["response"]
    )
    return {**WEIGHTS, "auto": auto}


def utility(values, w):
    # One point of overshoot or tail error consumes the same budget as 2% elsewhere.
    return (values * (2 / LIMITS)) @ np.asarray(w)


@dataclass
class Evidence:
    values: np.ndarray
    safe: np.ndarray
    replay_scores: object = None

    def floor(self, w):
        return utility(self.values, w).min(1)

    def qualifies(self, w):
        return (
            self.safe
            & (self.values >= -LIMITS).all((1, 2))
            & np.isfinite(self.values).all((1, 2))
            & (self.floor(w) >= 0.1)
        )


def select(sources, w):
    if not sources:
        raise ValueError("no source")
    ok = np.logical_and.reduce([s.qualifies(w) for s in sources])
    floor = np.minimum.reduce([s.floor(w) for s in sources])
    ok[0] = False
    return (int(np.argmax(np.where(ok, floor, -np.inf))) if ok.any() else 0), int(
        ok.sum()
    )


def rebase(model, ratio):
    """Move the recorded feedback paths to a common controller before searching."""
    delta = (ratio - 1) @ model.controller
    den = 1 + model.baseline.gain * delta
    if np.any(abs(den) < 0.1) or not np.isfinite(den).all():
        raise ValueError("singular reference")
    ctrl = ratio[:, None] * model.controller
    loop = replace(
        model.baseline, p=ctrl[0], i=ctrl[1], d=ctrl[2], gain=model.baseline.gain / den
    )
    return replace(model, controller=ctrl, baseline=loop)


@dataclass
class Source:
    plan: object
    models: list
    bodies: list
    scales: np.ndarray
    steps: np.ndarray
    activity: float
    evidence: Evidence

    @property
    def name(self):
        return self.plan.flight.profile.name


def step_scores(bodies, scales):
    return np.minimum.reduce([dynamics(m, scales)[:, :3] for m in bodies])


def package(gains, safe, steps, scores=None):
    dynamic = np.broadcast_to(steps[:, None, :], gains.shape)
    return Evidence(np.concatenate([gains, dynamic], axis=2), safe, scores)


def replay(plan, bodies, b, scales, seed):
    score = assess(bodies, b, scales, np.expm1(plan.record.fit.predict(b)), seed)
    return score.admissible().all(0) & (score.gains().min(0) >= -2), score


def spectral(models, b, rate, scales):
    _, fft = spectra(b, rate)
    values = []
    for s in scales:
        w, _ = changes(models, s)
        values.append([combined(m, fft, s, w).scores(fft[0]) for m in models])
    return np.array(values)


def source(plan, target=None):
    f = plan.flight
    p = f.profile
    if not plan.bodies:
        raise ValueError("missing physical models")
    active = plan.record.active()
    b = f.blocks[:, active & (f.groups % 5 == 3)]
    activity = style(f.blocks[:, active & (f.groups % 5 < 3)], p.rate)
    models, bodies, scales, gains, safe = (
        plan.models,
        plan.bodies,
        plan.scales,
        plan.gains,
        plan.safe,
    )
    if target is not None:
        if not compatible(p, target):
            raise ValueError("incompatible source or target leakage")
        ratio = target.pid / p.pid
        if np.any(ratio != 1):
            models = [rebase(m, ratio) for m in models]
            bodies = [replace(m, pid=tuple(m.pid * ratio)) for m in bodies]
            scales = grid(target.pid)
            gains = spectral(models, b, p.rate, scales)
            safe, _ = replay(plan, bodies, b, scales, 7)
    steps = step_scores(bodies, scales)
    if not safe[0] or not np.isfinite(steps[0]).all():
        raise ValueError("invalid baseline")
    return Source(
        plan, models, bodies, scales, steps, activity, package(gains, safe, steps)
    )


def test_evidence(src, b, ids, h=None, *, target_steps=None, seed=(17, 23, 31, 43)):
    scales = src.scales[ids]
    rate = src.plan.flight.profile.rate
    safe, scores = replay(src.plan, src.bodies, b, scales, seed)
    if h is None:
        gains = spectral(src.models, b, rate, scales)
    else:
        hz, fft = spectra(b, rate)
        if not np.allclose(hz, h[0], rtol=0.0002):
            raise ValueError("frequency grid")
        gains = np.array([[anchored(src.models[0], h[1], fft, s)] for s in scales])
    return package(
        gains, safe, src.steps[ids] if target_steps is None else target_steps, scores
    )


@dataclass(frozen=True)
class Example:
    flight: str
    preference: str
    margin: float
    passed: bool


def calibrate(examples, target, preference, margin):
    """Equal flight weights. Two fixed utility strata with one success and one failure prior."""
    pooled = {}
    matched = {}
    for e in examples:
        if e.flight == target or e.preference != preference:
            continue
        pooled.setdefault(e.flight, []).append(e.passed)
        if (e.margin >= 1) == (margin >= 1):
            matched.setdefault(e.flight, []).append(e.passed)

    def rate(group):
        return (1 + sum(np.mean(v) for v in group.values())) / (2 + len(group))

    return rate(matched), rate(pooled), len(matched)
