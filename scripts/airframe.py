"""Experimental eRPM-to-angular-acceleration model in Blackbox coordinates."""

from dataclasses import dataclass, replace

import numpy as np
from propulsion import Model


@dataclass(frozen=True)
class Spectrum:
    derivative: np.ndarray
    q: np.ndarray
    squared: np.ndarray
    linear: np.ndarray
    acceleration: np.ndarray


def spectrum(blocks, rate):
    n = blocks.shape[-1]
    hz = np.fft.rfftfreq(n, 1 / rate)
    keep = (hz >= 5) & (hz <= 45)
    q = np.exp(-2j * np.pi * hz[keep] / rate)

    def fft(x):
        return np.fft.rfft((x - x.mean(-1, keepdims=True)) * np.hanning(n))[..., keep]

    rpm = blocks[10:14] / 1000
    gyro = blocks[1]
    return Spectrum(
        rate * (1 - q),
        q,
        fft(rpm**2),
        fft(rpm),
        fft(rate * np.diff(gyro, axis=-1, prepend=gyro[:, :1])),
    )


@dataclass(frozen=True)
class Body:
    model: Model
    weights: tuple[float, ...]
    reaction: float
    linear: bool = False
    squared_reaction: float = 0.0

    @classmethod
    def baseline(cls, model):
        return cls(
            model,
            tuple(model.acceleration * np.array(model.signs) / 4),
            0.0,
            squared_reaction=model.acceleration * model.lead,
        )

    def predict(self, s):
        m = self.model
        torque = np.einsum(
            "i,ijk->jk", self.weights, s.linear if self.linear else s.squared
        )
        torque += s.derivative * (
            self.reaction * np.einsum("i,ijk->jk", m.signs, s.linear) / 4
            + self.squared_reaction * np.einsum("i,ijk->jk", m.signs, s.squared) / 4
        )
        return torque * s.q**m.delay * s.derivative / (s.derivative + m.damping)

    def loss(self, s):
        target = s.acceleration
        if not np.any(target):
            raise ValueError("no acceleration")
        return float(
            np.sum(abs(self.predict(s) - target) ** 2) / np.sum(abs(target) ** 2)
        )


def estimate(
    model,
    blocks,
    axis,
    *,
    asymmetric=False,
    linear=False,
    damping=True,
    window_weights=None,
):
    """Fit real torques on complex spectra. Never regress on measured body rates."""
    if not np.all(np.isfinite(blocks[10:14]) & (blocks[10:14] > 0)):
        raise ValueError("invalid eRPM")
    s = spectrum(blocks, model.rate)
    signs = np.array(model.signs)
    basis = [signs]
    if asymmetric:
        # The three orthogonal complements include the collective component.
        basis.extend(
            v
            for v in np.array(
                [[1, 1, 1, 1], [1, 1, -1, -1], [1, -1, 1, -1], [1, -1, -1, 1]]
            )
            if v @ signs == 0
        )
    basis = np.array(basis, dtype=float) / 4
    x = np.einsum("ij,jkl->ikl", basis, s.linear if linear else s.squared)
    if axis == "yaw":
        reaction = np.einsum("i,ijk->jk", basis[0], s.linear) * s.derivative
        x = np.concatenate((x, reaction[None]))
    if not np.any(x[0]) or not np.any(s.acceleration):
        raise ValueError("no excitation")
    target = s.acceleration
    if window_weights is not None:
        w = np.asarray(window_weights)
        if w.shape != (blocks.shape[1],) or not np.all(np.isfinite(w) & (w > 0)):
            raise ValueError("invalid window weights")
        scale = np.sqrt(w[:, None])
        x = x * scale
        target = target * scale
    # Reduce the search to frequency-wise normal equations, one per window pool.
    xx = np.einsum("iwf,jwf->ijf", x.conj(), x).real
    xy = np.einsum("iwf,wf->if", x.conj(), target)
    energy = (abs(target) ** 2).sum()
    best = None
    drag_grid = (0, 5, 10, 20, 40, 80, 160) if damping else (0,)
    for drag in drag_grid:
        transfer = s.derivative / (s.derivative + drag)
        gram = xx @ (abs(transfer) ** 2)
        ridge = np.diag(gram) * 0.02
        ridge[0] = 0
        if asymmetric:
            ridge[1:4] += gram[0, 0] * 0.1
        penalized = gram + np.diag(ridge)
        for delay in range(1, 1 + round(model.rate * 0.006)):
            cross = (xy @ (transfer * s.q**delay).conj()).real
            coef = np.linalg.lstsq(penalized, cross, rcond=None)[0]
            if axis == "yaw" and coef[-1] < 0:
                coef[:-1] = np.linalg.lstsq(
                    penalized[:-1, :-1], cross[:-1], rcond=None
                )[0]
                coef[-1] = 0
            weights = coef[: len(basis)] @ basis
            if np.any(weights * signs <= 0):
                continue
            loss = 1 + (coef @ gram @ coef - 2 * coef @ cross) / energy
            if best is None or loss < best[0]:
                best = loss, weights, coef, delay, drag
    if best is None:
        raise ValueError("inconsistent rotor signs")
    loss, weights, coef, delay, drag = best
    reaction = float(coef[-1]) if axis == "yaw" else 0.0
    # Local projection for the V3 loop. Other motor contrasts are held fixed.
    tangent = 2 * float(blocks[10:14].mean() / 1000)
    gain = float(coef[0]) / tangent if linear else float(coef[0])
    effective = replace(
        model,
        acceleration=gain,
        delay=delay,
        damping=drag,
        lead=reaction / (tangent * gain),
        body_fit=float(1 - loss),
    )
    return Body(effective, tuple(weights), reaction, linear)
