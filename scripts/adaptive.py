"""V27. Cross-fitted first stages, delayed motor paths and spectral stacking."""

from dataclasses import dataclass

import numpy as np
from instrumental import METHODS, identify, transfer, transforms
from observer import project

BASE = (*METHODS, "h1")


def diagonal(a):
    return a.diagonal(axis1=1, axis2=2)


def energy(x):
    return (abs(x) ** 2).sum(-1)


def predict_motor(r, u, test):
    slope = (r.conj() * u).sum(-1) / np.maximum(energy(r), 1e-12)
    return slope[..., None] * test


def skill(actual, predicted):
    p = energy(actual)
    return np.where(p > 1e-12, 1 - energy(actual - predicted) / np.maximum(p, 1e-12), 0)


def delayed(hz, response, power, rate, target=None):
    """Signed first order with a separate transport delay for each path."""
    delay, tau = np.meshgrid(np.arange(13), [0, 2, 5, 10, 20, 40, 80])
    q = np.exp(-2j * np.pi * hz / rate)
    pole = np.exp(-1000 / (rate * np.maximum(tau.reshape(-1, 1), 1e-6)))
    bank = q ** delay.reshape(-1, 1) * (1 - pole) / (1 - pole * q)
    w = power / np.maximum(power.sum(0), 1e-12)
    xy = np.einsum("kf,fji,fi->kji", bank.conj(), response, w).real
    xx = (abs(bank) ** 2 @ w)[:, None, :] + 1e-12
    best = (xy**2 / xx).argmax(0)
    gain = np.take_along_axis(xy / xx, best[None], axis=0)[0]
    if target is not None:
        q = np.exp(-2j * np.pi * target / rate)
        bank = q ** delay.reshape(-1, 1) * (1 - pole) / (1 - pole * q)
    return (
        bank[best].transpose(2, 0, 1) * gain * (1 - np.eye(3)),
        delay.ravel()[best],
        tau.ravel()[best],
    )


def spectra(b, signs, rate):
    return transforms(project(signs, b[6:10]), b[21:24], b[14:17], rate)


def candidates(b, rate, target=None):
    models = identify(b, rate)
    signs = models["direct"].plant.signs
    hz, u, _, _ = spectra(b, signs, rate)
    paths, delay, tau = delayed(hz, models["mimo"].empirical, energy(u), rate, target)
    h1 = diagonal(models["direct"].empirical)
    if target is not None:
        # Match 1023 difference bins to 1024 gyro bins. Only empirical
        # estimates use interpolation, evaluate physical models exactly.
        if np.max(abs(target - hz[: len(target)])) > np.diff(hz).min() / 2:
            raise ValueError("unmatched spectral grid")
        h1 = np.stack([np.interp(target, hz, c) for c in h1.T], axis=1)
        hz = target
    responses = {k: transfer(m.plant, hz) for k, m in models.items()}
    curves = np.stack(
        [
            *(diagonal(v) for v in responses.values()),
            h1,
        ]
    )
    return hz, signs, responses, curves, paths, delay, tau


def weights(loss, first):
    # A weak first stage excludes both instrumented estimators.
    eligible = np.ones_like(loss, dtype=bool)
    eligible[[1, 3]] = first >= 0.1
    cost = np.where(eligible, loss, np.inf)
    w = np.exp(-(cost - cost.min(0)) / 0.05)
    return w / w.sum(0)


@dataclass
class Fit:
    hz: np.ndarray
    signs: np.ndarray
    responses: dict
    first: np.ndarray
    mix: np.ndarray
    physical: np.ndarray
    path_gain: np.ndarray
    agreement: np.ndarray
    keep: np.ndarray
    delay: np.ndarray
    tau: np.ndarray


def fit(b, groups, rate, target=None):
    # Each 2 s group belongs to exactly one validation fold.
    chunks = np.array_split(np.unique(groups), 3)
    if any(not len(c) for c in chunks):
        raise ValueError("need three temporal groups")
    folds = []
    paths = []
    for chunk in chunks:
        test = np.isin(groups, chunk)
        train = b[:, ~test]
        _, signs, _, curves, path, _, _ = candidates(train, rate)
        _, ut, _, rt = spectra(train, signs, rate)
        _, u, y, r = spectra(b[:, test], signs, rate)
        residual = y[None] - curves[..., None] * u[None]
        # Test each cross term separately against the direct diagonal residual.
        cross = path[..., None] * u[:, None]
        rel = energy(residual[0][:, :, None] - cross).sum(0)
        base = energy(residual[0]).sum(0)[:, None]
        paths.append(path)
        folds.append(
            (
                u,
                predict_motor(rt, ut, r),
                y,
                residual,
                1 - rel / np.maximum(base, 1e-12),
            )
        )
    u, predicted, y, residual = [
        np.concatenate(col, axis=-1) for col in list(zip(*folds, strict=True))[:4]
    ]
    first = skill(u, predicted)
    loss = energy(residual) / np.maximum(energy(y), 1e-12)
    mix = weights(loss, first)
    physical = weights(loss[:-1], first)
    gains = np.stack([f[-1] for f in folds])
    agreement = np.minimum.reduce(
        [
            (a.conj() * c).real.sum(0)
            / np.maximum(np.sqrt((abs(a) ** 2).sum(0) * (abs(c) ** 2).sum(0)), 1e-12)
            for a, c in zip(paths, paths[1:] + paths[:1], strict=True)
        ]
    )
    keep = (gains.min(0) > 0) & (agreement >= 0.75) & ~np.eye(3, dtype=bool)
    hz, signs, responses, curves, path, delay, tau = candidates(b, rate, target)
    first, mix = first[: len(hz)], mix[:, : len(hz)]
    adaptive = np.where(first >= 0.1, curves[1], curves[0])[:, :, None] * np.eye(3)
    responses["adaptive"] = adaptive
    responses["dynamic"] = adaptive + path * keep
    responses["stacked"] = (mix * curves).sum(0)[:, :, None] * np.eye(3) + path * keep
    physical = physical[:, : len(hz)]
    responses["physical"] = (physical * curves[:-1]).sum(0)[:, :, None] * np.eye(
        3
    ) + path * keep
    return Fit(
        hz,
        signs,
        responses,
        first,
        mix,
        physical,
        gains.min(0),
        agreement,
        keep,
        delay,
        tau,
    )
