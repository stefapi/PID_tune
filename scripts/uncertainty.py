"""Estimate window-level uncertainty and reweight the V4 airframe identification."""

from dataclasses import dataclass
from math import ceil

import numpy as np
from airframe import Body, estimate, spectrum
from coupled import Envelope, disturbance_design, envelope
from propulsion import identify


def residual(body, blocks):
    s = spectrum(blocks, body.model.rate)
    return s.acceleration - body.predict(s), s.acceleration


def amplitude(error, n):
    """Hann-corrected band RMS in degrees/s² for each window."""
    return np.sqrt(2 * (abs(error) ** 2).sum(-1) / (n * (np.hanning(n) ** 2).sum()))


def refit(model, blocks, axis, weights=None):
    return estimate(
        model,
        blocks,
        axis,
        asymmetric=axis == "pitch",
        damping=axis == "pitch",
        window_weights=weights,
    )


def adaptive_weights(log_rms, center=None):
    """Bound the relative influence of a window even for near-zero predicted noise."""
    if center is None:
        center = np.median(log_rms)
    ratio = np.clip(center - log_rms, -np.log(2), np.log(2))
    return np.exp(2 * ratio)


@dataclass(frozen=True)
class Identification:
    baseline: Body
    weighted: Body
    context: Envelope
    pilot: Envelope
    constant: float
    effective: float
    center: float

    def predict(self, blocks):
        return np.maximum(
            0,
            self.context.predict(disturbance_design(blocks, self.baseline.model.rate)),
        )

    def errors(self, blocks):
        values = []
        for body in (self.baseline, self.weighted):
            error, target = residual(body, blocks)
            if not np.any(target):
                raise ValueError("no excitation")
            values.append(np.linalg.norm(error) / np.linalg.norm(target))
        return 100 * np.array(values)


def learn(blocks, groups, session, axis):
    model = identify(blocks[:14], session, axis)
    base = Body.baseline(model) if axis == "roll" else refit(model, blocks, axis)
    # Estimate typical errors out of sample. The inner fits reuse only the clock
    # and motor orientation, never the outer fit's gain, lag or damping.
    unique, ids = np.unique(groups, return_inverse=True)
    if len(unique) < 3:
        raise ValueError("few training groups")
    rms = np.empty(len(groups))
    for k in range(3):
        held = ids % 3 == k
        inner = refit(model, blocks[:, ~held], axis)
        rms[held] = amplitude(residual(inner, blocks[:, held])[0], blocks.shape[-1])
    x = disturbance_design(blocks, model.rate)
    context = envelope(x, rms)
    prediction = np.maximum(0, context.predict(x))
    weights = adaptive_weights(prediction)
    weighted = refit(model, blocks, axis, weights)
    effective = weights.sum() ** 2 / (weights @ weights)
    return Identification(
        base,
        weighted,
        context,
        envelope(x[:, -2:], rms),
        float(np.median(np.log1p(rms))),
        float(effective),
        float(np.median(prediction)),
    )


def block_max(values, groups):
    return np.array([values[groups == g].max(axis=0) for g in np.unique(groups)])


def calibrate(fit, blocks, groups):
    """One-sided 80% block bound, calibrated independently of the fit."""
    if len(np.unique(groups)) < 4:
        return None
    return {
        name: calibration_offsets(body, fit.predict(blocks), blocks, groups)
        for name, body in (("v4", fit.baseline), ("v6", fit.weighted))
    }


def calibration_offsets(body, prediction, blocks, groups):
    y = np.log1p(amplitude(residual(body, blocks)[0], blocks.shape[-1]))
    scores = block_max(np.column_stack([y, y - prediction]), groups)
    rank = ceil(0.8 * (len(scores) + 1))
    return np.sort(scores, axis=0)[rank - 1]


def evaluate(fit, bound, blocks, groups):
    prediction = fit.predict(blocks)
    x = disturbance_design(blocks, fit.baseline.model.rate)
    pilot = np.maximum(0, fit.pilot.predict(x[:, -2:]))
    result = {"windows": len(groups), "groups": len(np.unique(groups))}
    for name, body in (("v4", fit.baseline), ("v6", fit.weighted)):
        limits = None if bound is None else bound[name]
        scores = score_uncertainty(
            body, blocks, groups, prediction, pilot, fit.constant, limits
        )
        result.update({name + "_" + k: v for k, v in scores.items()})
    return result


def upper_bounds(prediction, bound):
    """Fixed and adaptive log limits using only source calibration and window context."""
    return np.maximum(
        0, np.column_stack([np.zeros_like(prediction), prediction]) + bound
    )


def score_uncertainty(body, blocks, groups, prediction, pilot, constant, bound):
    error, _ = residual(body, blocks)
    y = np.log1p(amplitude(error, blocks.shape[-1]))
    result = {
        "pilot_mae": np.mean(abs(y - pilot)),
        "constant_mae": np.mean(abs(y - constant)),
        "context_mae": np.mean(abs(y - prediction)),
    }
    if bound is not None:
        upper = upper_bounds(prediction, bound)
        misses = block_max(y[:, None] - upper, groups)
        for i, name in enumerate(("fixed", "adaptive")):
            result[name + "_covered"] = int((misses[:, i] <= 0).sum())
            result[name + "_limit"] = np.median(np.expm1(upper[:, i]))
            result[name + "_loss"] = np.maximum(
                0.8 * misses[:, i], -0.2 * misses[:, i]
            ).mean()
    return result
