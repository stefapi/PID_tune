"""Fit a common closed-loop response across flights with different PID profiles."""

from dataclasses import dataclass

import numpy as np
from differential import Loop, family, fit, medoid_index, smooth, spectra


@dataclass(frozen=True)
class Profile:
    name: str
    identity: tuple
    axis: str
    rate: float
    pid: np.ndarray
    filters: tuple

    def __post_init__(self):
        if self.pid.shape != (3,) or not np.all(np.isfinite(self.pid) & (self.pid > 0)):
            raise ValueError("invalid PID")
        if not np.isfinite(self.rate) or self.rate <= 0:
            raise ValueError("invalid cadence")


@dataclass(frozen=True)
class Flight:
    profile: Profile
    blocks: np.ndarray
    groups: np.ndarray


def compatible(a, b):
    return (
        a.name != b.name
        and a.axis == b.axis
        and all(a.identity)
        and a.identity == b.identity
        and a.filters == b.filters
        and abs(a.rate / b.rate - 1) <= 0.0002
    )


def controller(loop, scale):
    return np.array([loop.p, loop.i, loop.d]) * np.asarray(scale)[:, None]


def reclose(h, coefficients, scale):
    """Express a candidate injection curve at another controller setting."""
    p, i, d = coefficients
    kp, ki, kd = scale
    c = p + i
    changed = kp * p + ki * i
    den = c + h * (changed - c + (kd - 1) * d)
    return np.divide(
        h * changed,
        den,
        out=np.full_like(h, np.nan, dtype=complex),
        where=(abs(c) > 1e-12) & (abs(den) >= 0.1 * abs(c)),
    )


@dataclass(frozen=True)
class Evidence:
    profile: Profile
    hz: np.ndarray
    loop: Loop
    count: int
    rotations: tuple[Loop, ...]


def observe(flight):
    hz, fft = spectra(flight.blocks, flight.profile.rate)
    curves = family(hz)
    rotations = tuple(
        smooth(fit(fft[:, (flight.groups - k) % 5 < 3]), curves) for k in range(5)
    )
    return Evidence(flight.profile, hz, fit(fft), fft.shape[1], rotations)


def validate(sources, target):
    if not sources or len({s.profile.name for s in sources}) != len(sources):
        raise ValueError("missing or duplicate sources")
    if any(not compatible(s.profile, target) for s in sources):
        raise ValueError("incompatible source or target leakage")


def identify(sources, target):
    """Target metadata only. Balance losses by flight, irrespective of its length."""
    validate(sources, target)
    hz = sources[0].hz
    curves = family(hz)
    loss = np.zeros(len(curves))
    controllers = []
    for src in sources:
        if not np.allclose(src.hz, hz, rtol=0.0002):
            raise ValueError("frequency grid")
        loop = src.loop
        scaled = controller(loop, target.pid / src.profile.pid)
        if not np.isfinite(scaled).all():
            raise ValueError("invalid controller")
        controllers.append(scaled)
        # Compare in each source's native loop. Never average dissimilar PID responses.
        observed = loop.injection
        c = loop.coherence
        w = c / (np.maximum(0.05, 1 - c) * np.maximum(0.01, abs(observed) ** 2))
        if not np.isfinite(w).all() or w.sum() <= 0:
            raise ValueError("no excitation")
        expected = reclose(curves, scaled, src.profile.pid / target.pid)
        loss += (abs(expected - observed) ** 2 * (w / w.sum())).sum(1)
    if not np.isfinite(loss).any():
        raise ValueError("singular response")
    best = curves[np.nanargmin(loss)]
    p, i, d = np.mean(controllers, axis=0)
    if np.any(abs(p + i) < 1e-12):
        raise ValueError("invalid PI")
    return Loop(
        p, i, d, best / (p + i), np.mean([s.loop.coherence for s in sources], axis=0)
    )


def consensus_delta(sources, target, anchor):
    """Average one differential prediction per flight, in the same profile direction."""
    validate(sources, target)
    estimates = []
    for src in sources:
        changes = [
            loop.variation(target.pid / src.profile.pid)
            - loop.variation(anchor.pid / src.profile.pid)
            for loop in src.rotations
        ]
        index = medoid_index(changes)
        if index is None:
            return None
        estimates.append(changes[index])
    return np.mean(estimates, axis=0)
