"""Offline V15. Effective delays and band-limited linear prediction on unseen logs."""

from dataclasses import dataclass

import numpy as np
from airframe import spectrum
from flight_risk import local_models
from temporal import temporal
from uncertainty import learn


def phase(hz, ms):
    return np.exp(-2j * np.pi * hz * np.asarray(ms)[..., None] / 1000)


def pole(hz, rate, ms):
    """Discrete first order low-pass, with zero denoting bypass."""
    ms = np.asarray(ms, float)[..., None]
    a = np.exp(-1000 / (rate * np.maximum(ms, 1e-10)))
    return (1 - a) / (1 - a * phase(hz, 1000 / rate))


@dataclass
class Path:
    delay: float
    slow: float
    fast: float
    gain: float
    explained: float
    low: float
    high: float

    def response(self, hz, rate):
        return (
            self.gain
            * phase(hz, self.delay)
            * pole(hz, rate, self.slow)
            * pole(hz, rate, self.fast)
        )


def fit_path(x, y, hz, rate, kind):
    """Profile positive gain analytically. Report near-equivalent delay range."""
    if kind not in ("motor", "direct", "body", "single"):
        raise ValueError("unknown path")
    delays = np.arange(-8 if kind == "body" else 0, 12.01, 0.25)
    slow = [0] if kind == "body" else np.arange(5, 81, 1)
    fast = np.arange(6) if kind == "motor" else [0]
    power = (abs(x) ** 2).sum(0)
    cross = (x.conj() * y).sum(0)
    energy = (abs(y) ** 2).sum()
    if not energy or not power.sum():
        raise ValueError("unexcited path")
    filters = pole(hz, rate, slow)[:, None, :] * pole(hz, rate, fast)[None, :, :]
    bank = filters.reshape(-1, len(hz))
    projection = (phase(hz, delays).conj() @ (bank.conj() * cross).T).real
    norm = abs(bank) ** 2 @ power
    gain = np.maximum(0, projection) / norm
    score = gain * projection / energy
    i, j = np.unravel_index(score.argmax(), score.shape)
    best = score[i, j]
    if not np.isfinite(best) or best <= 0:
        raise ValueError("no positive fit")
    near = delays[score.max(1) >= best - 0.005]
    return Path(
        delays[i],
        slow[j // len(fast)],
        fast[j % len(fast)],
        gain[i, j],
        best,
        near[0],
        near[-1],
    )


def wiener(x, y, penalty=0.02):
    """Complex frequency-wise ridge regression, scaled separately per channel."""
    a = x.transpose(2, 1, 0)
    norm = np.maximum(np.linalg.norm(a, axis=1), 1e-12)
    z = a / norm[:, None, :]
    h = z.conj().transpose(0, 2, 1)
    return (
        np.linalg.solve(h @ z + penalty * np.eye(len(x)), h @ y.T[..., None])[..., 0]
        / norm
    )


@dataclass
class Signals:
    hz: np.ndarray
    command: np.ndarray
    rpm: np.ndarray
    torque: np.ndarray
    base: np.ndarray
    measured: np.ndarray
    high: np.ndarray

    @property
    def inputs(self):
        return np.stack([self.rpm, self.command])


def extract(b, regimes):
    m = regimes.global_body.model
    rate = m.rate
    n = b.shape[-1]
    f = np.fft.rfftfreq(n, 1 / rate)
    keep = (f >= 5) & (f <= 45)
    u = np.einsum("i,ijk->jk", m.signs, b[6:10]) / 4
    command = np.fft.rfft((u - u.mean(1, keepdims=True)) * np.hanning(n))[:, keep]
    s = spectrum(b, rate)
    rpm = np.einsum("i,ijk->jk", m.signs, s.squared) / 4
    high = regimes.labels(b).astype(bool)
    base = np.empty_like(rpm)
    torque = np.empty_like(rpm)
    for k, body in enumerate(regimes.bodies):
        mask = high == k
        base[mask] = body.predict(s)[mask]
        torque[mask] = base[mask] / s.q**body.model.delay
    return Signals(f[keep], command, rpm, torque, base, s.acceleration, high)


@dataclass
class Timing:
    single: Path
    motor: Path
    body: Path
    corrected: Path
    direct: Path


def paths(s, mask, rate):
    hz = s.hz
    single = fit_path(s.command[mask], s.rpm[mask], hz, rate, "single")
    motor = fit_path(s.command[mask], s.rpm[mask], hz, rate, "motor")
    direct = fit_path(s.command[mask], s.measured[mask], hz, rate, "direct")
    torque = s.torque[mask]
    body = fit_path(torque, s.measured[mask], hz, rate, "body")
    corrected = fit_path(
        torque / pole(hz, rate, motor.fast), s.measured[mask], hz, rate, "body"
    )
    return Timing(single, motor, body, corrected, direct)


@dataclass
class Model:
    regimes: object
    timing: dict
    weights: dict

    def predict(self, b):
        s = extract(b, self.regimes)
        rate = self.regimes.global_body.model.rate
        out = {"v13": s.base}
        for name, t in self.timing.items():
            mask = {"all": np.ones_like(s.high), "low": ~s.high, "high": s.high}[name]
            for label, path, x in (
                ("single", t.single, s.command),
                ("motor", t.motor, s.command),
                ("direct", t.direct, s.command),
                ("delay", t.body, s.torque),
                ("filter", t.corrected, s.torque / pole(s.hz, rate, t.motor.fast)),
            ):
                key = label if name == "all" else label + "_variable"
                if key not in out:
                    out[key] = np.empty_like(s.base)
                out[key][mask] = x[mask] * path.response(s.hz, rate)
        for label, idx in CHANNELS.items():
            out[label] = np.einsum("iwf,fi->wf", s.inputs[idx], self.weights[label])

        def trace(z):
            return temporal(z, b.shape[-1], rate)

        return {"acceleration": trace(s.measured), "rpm_squared": trace(s.rpm)}, {
            k: trace(z) for k, z in out.items()
        }


CHANNELS = {"rpm_linear": [0], "command_linear": [1], "joint_linear": [0, 1]}


def train(flight, session, *, mask=None):
    if mask is None:
        mask = flight.groups % 5 < 3
    b = flight.blocks[:, mask]
    axis = flight.profile.axis
    fit = learn(b, flight.groups[mask], session, axis)
    m = fit.weighted.model
    regimes = local_models(b, fit, m, axis)
    s = extract(b, regimes)
    timing = {
        name: paths(s, ids, m.rate)
        for name, ids in (
            ("all", np.ones_like(s.high)),
            ("low", ~s.high),
            ("high", s.high),
        )
    }
    weights = {
        label: wiener(s.inputs[idx], s.measured) for label, idx in CHANNELS.items()
    }
    return Model(regimes, timing, weights)
