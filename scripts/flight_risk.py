"""Experimental V13: conditional dynamics and paired block bootstrap by flight."""

from dataclasses import dataclass

import numpy as np
from pareto import BUDGET, dynamics, reduction, utilities
from propulsion import replay
from robust import forcing
from uncertainty import adaptive_weights, refit, residual


def collective(blocks):
    return blocks[6:10].mean((0, 2))


@dataclass
class Regimes:
    split: float
    bodies: tuple
    global_body: object

    def labels(self, blocks):
        return (collective(blocks) > self.split).astype(int)

    def errors(self, blocks):
        ids = self.labels(blocks)
        base, y = residual(self.global_body, blocks)
        local = np.empty_like(base)
        for k, body in enumerate(self.bodies):
            mask = ids == k
            if mask.any():
                local[mask] = residual(body, blocks[:, mask])[0]
        return (
            100
            * np.array([np.linalg.norm(base), np.linalg.norm(local)])
            / np.linalg.norm(y)
        )


def identify_regimes(t):
    r = t.record
    b = r.blocks[:, r.groups % 5 < 3]
    return local_models(b, r.fit, t.models[1], r.axis)


def local_models(b, fit, model, axis):
    x = collective(b)
    split = np.median(x)
    w = adaptive_weights(fit.predict(b), fit.center)
    bodies = []
    for high in (False, True):
        # Soft pooling prevents poorly excited regimes from losing identifiability.
        weights = w * np.where((x > split) == high, 1.0, 0.25)
        bodies.append(refit(model, b, axis, weights))
    return Regimes(split, tuple(bodies), fit.weighted)


def bootstrap(groups, draws, seed):
    """Resample entire two-second groups, keeping all paired windows together."""
    keys, ids = np.unique(groups, return_inverse=True)
    if len(keys) < 2:
        raise ValueError("insufficient groups")
    n = len(keys)
    counts = np.random.default_rng(seed).multinomial(n, np.full(n, 1 / n), size=draws)
    weights = counts[:, ids]
    return weights / weights.sum(1, keepdims=True)


def headroom_stress(blocks, direction):
    """Halve remaining collective headroom toward one rail, preserving contrasts."""
    b = blocks.copy()
    motors = b[6:10]
    margin = (100 - motors.max(0)) if direction > 0 else -motors.min(0)
    motors += margin * 0.5
    return b


def replay_metrics(trial, regimes, donor, scales, local, stress=False):
    active = donor.active()
    b = donor.blocks[:, active]
    n = b.shape[1]
    rate = trial.models[1].rate
    labels = regimes.labels(b) if local else np.zeros(n, int)
    models = [x.model for x in regimes.bodies] if local else [trial.models[1]]
    noise = forcing(
        b.shape[-1], rate, np.expm1(trial.record.fit.predict(b)), (47, 53, 59)
    ).reshape(-1, n, b.shape[-1])
    count = len(noise) * (3 if stress else 1)
    metrics = np.empty((3, count, len(scales), n))
    stable = np.ones(len(scales), bool)
    for k, m in enumerate(models):
        radius = np.array([m.radius(s) for s in scales])
        stable &= (radius[0] < 1) & (radius < 1) & (1 - radius >= 0.9 * (1 - radius[0]))
        mask = labels == k
        if not mask.any():
            continue
        windows = np.tile(b[:14, mask], (1, len(noise), 1))
        disturbance = noise[:, mask].reshape(-1, b.shape[-1])
        if stress:
            windows = np.concatenate(
                [windows, headroom_stress(windows, -1), headroom_stress(windows, 1)],
                axis=1,
            )
            disturbance = np.tile(disturbance, (3, 1))
        out, clip, d = replay(m, windows, scales, disturbance=disturbance)
        for target, values in zip(
            metrics, ((out - windows[0]) ** 2, clip, d**2), strict=True
        ):
            target[:, :, mask] = (
                values[:, :, round(rate * 0.1) :]
                .mean(-1)
                .reshape(len(scales), count, -1)
                .transpose(1, 0, 2)
            )
    return metrics, stable, np.minimum.reduce([dynamics(m, scales) for m in models])


def simulate(metrics, weights, values, stable, dyn):
    # For each resampled flight take the worst paired gain over disturbance phases.
    error, clip, d = metrics @ weights.T
    risk = (clip > clip[:, :1] + 1e-14).any(0)
    gains = np.broadcast_to(values[:, None, :], (*risk.shape, len(BUDGET))).copy()
    gains[:, :, 3:7] = dyn[:, None, :]
    for j, x in ((0, error), (7, d)):
        gains[:, :, j] = reduction(np.sqrt(x).transpose(0, 2, 1)).min(0).T
    ok = stable[:, None] & ~risk & np.isfinite(gains).all(2) & (gains >= -BUDGET).all(2)
    utility = utilities(gains.reshape(-1, len(BUDGET)))
    success = {
        name: (ok & (score.reshape(ok.shape) > 0)).mean(1)
        for name, score in utility.items()
    }
    return risk.mean(1), success


def predict(trials, models, scales, values, local=True, stress=False):
    risks = []
    rates = []
    for i, trial in enumerate(trials):
        per_source = []
        for j, donor in enumerate(trials):
            if i == j:
                continue
            r = donor.record
            weights = bootstrap(r.groups[r.active()], 512, 1300 + j)
            metrics, stable, dyn = replay_metrics(
                trial, models[i], r, scales, local, stress
            )
            risk, success = simulate(metrics, weights, values, stable, dyn)
            risks.append(risk)
            per_source.append(success)
        rates.append({p: np.mean([s[p] for s in per_source], 0) for p in per_source[0]})
    # One fractional contribution per source, never count bootstrap draws as flights.
    return np.max(risks, 0), {
        p: (1 + np.sum([r[p] for r in rates], 0)) / (2 + len(rates)) for p in rates[0]
    }
