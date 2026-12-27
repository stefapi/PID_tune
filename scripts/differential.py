"""Closed-loop sensitivities from free flight only."""

from dataclasses import dataclass

import numpy as np
from study_closed_loop import project, ratio


@dataclass(frozen=True)
class Loop:
    p: np.ndarray
    i: np.ndarray
    d: np.ndarray
    gain: np.ndarray
    coherence: np.ndarray

    @property
    def injection(self):
        return self.gain * (self.p + self.i)

    def jacobian(self):
        """Complex sensitivities to relative P, I and D changes at the source PID."""
        h = self.injection
        return self.gain * np.stack([self.p * (1 - h), self.i * (1 - h), -self.d * h])

    def variation(self, scale, *, linear=False):
        """Finite or tangent injection response change. D acts on measured rate."""
        s = np.asarray(scale, dtype=float)
        if s.shape != (3,) or not np.isfinite(s).all() or np.any(s <= 0):
            raise ValueError("invalid PID ratios")
        dp, di, dd = s - 1
        dc = self.p * dp + self.i * di
        feedback = dc + self.d * dd
        delta = np.einsum("i,ij->j", s - 1, self.jacobian())
        if linear:
            return delta
        denominator = 1 + self.gain * feedback
        return ratio(delta, np.where(abs(denominator) >= 0.1, denominator, 0))


def fit(fft, *, instrument=False):
    r, y, p, i, d, f = fft
    e = r - y
    cp, ci, b = project(e, p), project(e, i), -project(y, d)
    # Equivalent excitation at the plant input with both feedback paths closed.
    w = (cp + ci) * r + f
    gain = ratio(project(r, y), project(r, w)) if instrument else project(w, y)
    coherence = np.clip(abs(project(w, y) * project(y, w)), 0, 1)
    return Loop(cp, ci, b, gain, coherence)


def spectra(blocks, rate):
    n = blocks.shape[-1]
    hz = np.fft.rfftfreq(n, 1 / rate)
    keep = (hz >= 5) & (hz <= 60)
    values = blocks[:6]
    fft = np.fft.rfft((values - values.mean(-1, keepdims=True)) * np.hanning(n))
    return hz[keep], fft[..., keep]


@dataclass(frozen=True)
class Analysis:
    main: Loop
    iv: Loop
    folds: tuple[Loop, ...]

    def predict(self, scale):
        delta = self.main.variation(scale)
        replicas = np.stack([m.variation(scale) for m in self.folds])
        # Delete-group jackknife dispersion of the complex response change.
        variance = (len(replicas) - 1) * np.mean(
            abs(replicas - replicas.mean(0)) ** 2, axis=0
        )
        power = abs(delta) ** 2
        weight = np.divide(
            power,
            power + variance,
            out=np.zeros_like(power),
            where=power + variance > 0,
        )
        return delta, weight, np.sqrt(variance)


def identify(fft, groups):
    unique, ids = np.unique(groups, return_inverse=True)
    if len(unique) < 5:
        raise ValueError("few blocks")
    folds = tuple(fit(fft[:, ids % 5 != k]) for k in range(5))
    return Analysis(fit(fft), fit(fft, instrument=True), folds)


def family(hz):
    """Stable closed-loop low-pass responses with unit DC gain and pure delay."""
    fn, zeta, delay = np.meshgrid(
        np.arange(6, 82, 2), np.arange(0.2, 1.51, 0.05), np.arange(0, 10.5, 0.5)
    )
    v = 1j * hz / fn.reshape(-1, 1)
    return np.exp(-2j * np.pi * hz * delay.reshape(-1, 1) * 0.001) / (
        1 + 2 * zeta.reshape(-1, 1) * v + v**2
    )


def smooth(loop, curves):
    # Approximate inverse variance of each empirical transfer from coherence.
    h = loop.injection
    valid = np.isfinite(h) & np.isfinite(loop.coherence)
    if not valid.any():
        raise ValueError("unexcited")
    coh = loop.coherence[valid]
    weights = coh / (np.maximum(0.05, 1 - coh) * np.maximum(0.01, abs(h[valid]) ** 2))
    if not weights.any():
        raise ValueError("unexcited")
    loss = (abs(curves[:, valid] - h[valid]) ** 2 * weights).sum(1)
    return Loop(
        loop.p,
        loop.i,
        loop.d,
        ratio(curves[loss.argmin()], loop.p + loop.i),
        loop.coherence,
    )


def regularize(model, curves):
    return Analysis(
        smooth(model.main, curves),
        smooth(model.iv, curves),
        tuple(smooth(m, curves) for m in model.folds),
    )


def medoid_index(changes):
    """Select a complete curve using only source repetitions, before scoring."""
    values = np.stack(changes)
    indices = np.flatnonzero(np.isfinite(values).all(axis=1))
    valid = values[indices]
    if len(valid) < 4:
        return None
    distances = np.linalg.norm(valid[:, None] - valid[None, :], axis=-1)
    return int(indices[distances.sum(axis=1).argmin()])
