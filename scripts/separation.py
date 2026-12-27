"""V16 offline diagnostics. Keep feedback reconstruction distinct from the plant."""

from dataclasses import dataclass

import numpy as np
from differential import Loop, family, fit, smooth, spectra
from study_closed_loop import close_loop, fit_plant, moments, plant
from temporal import temporal
from timing import extract


@dataclass(frozen=True)
class Calibration:
    gain: float
    groups: int
    accepted: bool
    spread: float
    similarity: float


def automatic(groups, y, x):
    """Stop at the first excited prefix with a stable leave-one-group-out scale."""
    keys, ids = np.unique(groups, return_inverse=True)
    stats = np.stack(
        [np.bincount(ids, weights=z.sum(1)) for z in (x * x, x * y, y * y)]
    )
    for count in range(6, len(keys) + 1):
        xx, xy, yy = stats[:, :count]
        power = xx.sum()
        if min(power, yy.sum()) <= 1e-10 or xx.max() > 0.4 * power:
            continue
        gain = xy.sum() / power
        if not 0.25 <= gain <= 4:
            continue
        spread = np.max(abs((xy.sum() - xy) / (power - xx) / gain - 1))
        similarity = xy.sum() / np.sqrt(power * yy.sum())
        if spread <= 0.15 and similarity >= 0.65:
            return Calibration(gain, count, True, spread, similarity)
    return Calibration(1.0, len(keys), False, np.nan, np.nan)


@dataclass
class Separation:
    hz: np.ndarray
    controller: np.ndarray
    direct: np.ndarray
    iv: np.ndarray
    physical: np.ndarray
    closed: np.ndarray
    baseline: Loop

    def injection(self, scale):
        return {
            **{
                key: close_loop(getattr(self, key), self.controller, scale)
                for key in ("direct", "iv", "physical", "closed")
            },
            "v8": self.baseline.injection + self.baseline.variation(scale),
        }


def closed_fit(hz, fft, ctrl):
    """Fit the forward plant through the closed-loop response to PI reference + FF."""
    r, y, _, _, _, ff = fft
    w = (ctrl[0] + ctrl[1]) * r + ff
    energy = (abs(w) ** 2).sum(0)
    if not np.isfinite(energy).all() or energy.sum() <= 1e-12:
        raise ValueError("unexcited loop")
    cross = (w.conj() * y).sum(0)
    s = 2j * np.pi * hz
    gains = np.geomspace(1, 1e5, 121)
    lag, delay = np.meshgrid(
        np.arange(1, 32, 2) * 0.001, np.arange(0, 12.5, 0.5) * 0.001
    )
    basis = np.exp(-delay.ravel()[:, None] * s) / (s * (1 + lag.ravel()[:, None] * s))
    best = np.inf
    chosen = None
    for chunk in np.array_split(gains, 11):
        g = (chunk[:, None, None] * basis).reshape(-1, len(hz))
        den = 1 + g * ctrl.sum(0)
        valid = (abs(den) >= 0.4).all(1)
        transfer = g[valid] / den[valid]
        if not len(transfer):
            continue
        loss = (abs(transfer) ** 2 @ energy) - 2 * (transfer.conj() @ cross).real
        j = np.argmin(loss)
        if loss[j] < best:
            chosen = g[valid][j]
            best = loss[j]
    if chosen is None:
        raise ValueError("unidentifiable closed loop")
    return chosen


def identify(b, rate):
    hz, fft = spectra(b, rate)
    terms, iv, direct, coherence = moments(fft)
    loop = fit(fft)
    ctrl = np.stack([loop.p, loop.i, loop.d])
    weights = np.linalg.norm(fft[0], axis=0) * np.sqrt(coherence)
    params = fit_plant(hz, terms, weights)
    if params is None:
        raise ValueError("insufficient excitation")
    return Separation(
        hz,
        ctrl,
        direct,
        iv,
        plant(hz, params),
        closed_fit(hz, fft, ctrl),
        smooth(loop, family(hz)),
    )


def feedback_ratio(ctrl, scale):
    """Inverse feedback hypothesis for the disturbance-driven part of the signal."""
    k = ctrl.sum(0)
    changed = np.asarray(scale) @ ctrl
    if np.any(abs(changed) < 1e-10) or not np.isfinite(changed).all():
        raise ValueError("unidentifiable feedback")
    return k / changed


def reconstruct(model, sep, b, scale):
    s = extract(b, model.regimes)
    rate = model.regimes.global_body.model.rate
    n = b.shape[-1]
    keep = sep.hz <= 45
    if not np.allclose(sep.hz[keep], s.hz):
        raise ValueError("frequency mismatch")
    w = model.weights["joint_linear"]
    base = np.einsum("iwf,fi->wf", s.inputs, w)
    change = feedback_ratio(sep.controller[:, keep], scale)
    # Estimate the plant response to logged PID effort, without target gyro.
    _, fft = spectra(b, rate)
    u = fft[2:6].sum(0)[:, keep]
    derivative = rate * (1 - np.exp(-2j * np.pi * s.hz / rate))
    values = {
        "v15": base,
        "feedback": base * change,
        "physical": u * sep.physical[keep] * derivative,
        "closed": u * sep.closed[keep] * derivative,
    }
    for i, name in enumerate(("p_only", "i_only", "d_only")):
        single = np.ones(3)
        single[i] = scale[i]
        values[name] = base * feedback_ratio(sep.controller[:, keep], single)

    def trace(x):
        return temporal(x, n, rate)

    return (
        trace(s.measured),
        {k: trace(x) for k, x in values.items()},
        trace(s.rpm),
        trace(s.command * model.timing["all"].single.response(s.hz, rate)),
    )
