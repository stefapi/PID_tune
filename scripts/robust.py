"""Experimental finite-scenario PID search. No production settings exported."""

from dataclasses import dataclass
from itertools import product

import numpy as np
from propulsion import identify, replay
from uncertainty import refit


def grid(pid):
    """Integer neighbours around the actual settings, incumbent first."""
    pid = np.asarray(pid)
    if (
        pid.shape != (3,)
        or not np.issubdtype(pid.dtype, np.integer)
        or np.any(pid <= 0)
    ):
        raise ValueError("inactive gain")
    step = np.maximum(1, np.rint(0.05 * pid).astype(int))
    values = pid + step * np.array(list(product((0, -1, 1), repeat=3)))
    return values[(10 * abs(values - pid) <= pid).all(1)] / pid


def ensemble(record, session):
    fit = record.fit
    models = [fit.baseline.model, fit.weighted.model]
    train = record.groups % 5 < 3
    subsets = [(train & (record.groups % 5 != k), None) for k in range(3)]
    dynamic = session["parameters"].get("dterm_lpf1_dyn_hz", {}).get("value") or {}
    if dynamic.get("min") and dynamic.get("max"):
        subsets.extend((train, key) for key in ("min", "max"))
    for mask, endpoint in subsets:
        blocks = record.blocks[:14, mask]
        model = identify(blocks, session, record.axis, endpoint=endpoint)
        if model.signs != models[0].signs:
            raise ValueError("inconsistent mixer")
        models.append(refit(model, blocks, record.axis).model)
    return models


def forcing(n, rate, rms, seed):
    """Paired opposite phases of a band-limited stress signal and a clean replay."""
    if isinstance(seed, tuple):
        draws = [forcing(n, rate, rms, k) for k in seed]
        return np.concatenate([draws[0], *(x[len(rms) :] for x in draws[1:])])
    rng = np.random.default_rng(seed)
    hz = np.fft.rfftfreq(n, 1 / rate)
    x = rng.normal(size=(len(rms), n))
    noise = np.fft.irfft(np.fft.rfft(x) * ((hz >= 5) & (hz <= 45)), n=n)
    noise *= rms[:, None] / np.sqrt(np.mean(noise**2, axis=1, keepdims=True))
    return np.concatenate([np.zeros_like(noise), noise, -noise])


@dataclass(frozen=True)
class Scores:
    tracking: np.ndarray
    clip: np.ndarray
    effort: np.ndarray
    radius: np.ndarray

    def admissible(self):
        # Keep at least 90% of the initial distance to the unit circle.
        return (
            (self.radius[:, 0:1] < 1)
            & (self.radius < 1)
            & (1 - self.radius >= 0.9 * (1 - self.radius[:, 0:1]))
            & (self.clip <= self.clip[:, 0:1])
            & (self.effort <= 1.02 * self.effort[:, 0:1])
            & np.isfinite(self.tracking)
        )

    def gains(self):
        base = self.tracking[:, 0:1]
        return 100 * np.divide(
            base - self.tracking,
            base,
            out=np.zeros_like(self.tracking, dtype=float),
            where=base > 1e-12,
        )

    def choose(self, nominal=False):
        rows = slice(0, 1) if nominal else slice(None)
        improvement = self.gains()[rows].min(0)
        passed = self.admissible()[rows].all(0) & (improvement >= 0.1)
        passed[0] = False
        if not passed.any():
            return 0
        return int(np.argmax(np.where(passed, improvement, -np.inf)))


def assess(models, b, scales, rms, seed):
    if not np.all(scales[0] == 1):
        raise ValueError("missing incumbent")
    if np.shape(rms) != (b.shape[1],) or not np.all(np.isfinite(rms) & (rms >= 0)):
        raise ValueError("invalid uncertainty")
    rate = models[0].rate
    disturbance = forcing(b.shape[-1], rate, rms, seed)
    count = len(disturbance) // len(rms)
    blocks = np.tile(b[:14], (1, count, 1))
    tail = slice(round(0.1 * rate), None)

    def average(values):
        x = values[:, :, tail].reshape(len(scales), count, -1)
        return x.mean(-1).T

    metrics = []
    for m in models:
        out, clip, d = replay(m, blocks, scales, disturbance=disturbance)
        metrics.append(
            (
                np.sqrt(average((out - blocks[0]) ** 2)),
                average(clip),
                np.sqrt(average(d**2)),
                np.tile([m.radius(s) for s in scales], (count, 1)),
            )
        )
    return Scores(*(np.concatenate(x) for x in zip(*metrics, strict=True)))
