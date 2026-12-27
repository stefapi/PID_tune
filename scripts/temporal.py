"""V14. Estimate band-limited angular acceleration from recorded propulsion inputs."""

from dataclasses import dataclass

import numpy as np
from airframe import spectrum
from coupled import disturbance_design, envelope, smooth
from flight_risk import Regimes, local_models
from uncertainty import learn

VARIANTS = {"v13": 0, "rpm": 2, "voltage": 4, "aero": 6, "v14": 9}


def design(b, rate, signs, reference):
    """No gyro, PID outputs or future samples in the physical regressors."""
    rpm = b[10:14] / 1000
    v = b[20]
    if (
        not np.isfinite(v).all()
        or np.any(v <= 0)
        or not np.isfinite(reference)
        or reference <= 0
    ):
        raise ValueError("invalid battery telemetry")

    def contrast(x):
        return np.einsum("m,mwt->wt", signs, x) / 4

    torque = contrast(rpm**2)
    load = rpm.mean(0)
    voltage = v / reference - 1
    omega = smooth(b[0], rate, 0.010)
    wake = smooth(load, rate, 0.080)
    deficit = np.maximum(wake - load, 0)
    memory = smooth(deficit, rate, 0.120)
    recovery = np.maximum(load - smooth(load, rate, 0.020), 0)
    wash = memory * recovery
    return np.stack(
        [
            contrast(rpm**3),
            torque * load,
            torque * voltage,
            contrast(rpm) * voltage,
            -omega * load,
            -omega * abs(omega),
            torque * deficit,
            torque * wash,
            omega * wash,
        ]
    ), wash


def temporal(z, n, rate):
    """Recover the middle half of Hann-windowed 5–45 Hz traces in deg/s²."""
    hz = np.fft.rfftfreq(n, 1 / rate)
    keep = (hz >= 5) & (hz <= 45)
    full = np.zeros((*z.shape[:-1], len(hz)), complex)
    full[..., keep] = z
    mid = slice(n // 4, 3 * n // 4)
    return np.fft.irfft(full, n=n)[..., mid] / np.hanning(n)[mid]


def project(b, regimes, reference):
    m = regimes.global_body.model
    rate = m.rate
    n = b.shape[-1]
    raw, wash = design(b, rate, m.signs, reference)
    labels = regimes.labels(b)
    freq = np.fft.rfftfreq(n, 1 / rate)
    features = np.fft.rfft((raw - raw.mean(-1, keepdims=True)) * np.hanning(n))[
        ..., (freq >= 5) & (freq <= 45)
    ]
    base = np.empty(features.shape[1:], complex)
    obs = np.empty_like(base)
    for k, body in enumerate(regimes.bodies):
        mask = labels == k
        if not mask.any():
            continue
        s = spectrum(b[:, mask], rate)
        base[mask] = body.predict(s)
        obs[mask] = s.acceleration
        features[:, mask] *= (
            s.q**body.model.delay * s.derivative / (s.derivative + body.model.damping)
        )
    mid = wash[:, n // 4 : 3 * n // 4]
    return (
        temporal(obs, n, rate),
        temporal(base, n, rate),
        temporal(features, n, rate),
        mid.max(1),
    )


def ridge(x, y):
    # Fixed shrinkage on energy-normalised features. Keep drag dissipative.
    result = np.zeros(len(x))
    a = x.reshape(len(x), -1)
    norm = np.linalg.norm(a, axis=1)
    ids = np.flatnonzero(norm > 1e-10)
    while len(ids):
        u = a[ids] / norm[ids, None]
        beta = (
            np.linalg.solve(u @ u.T + 0.25 * np.eye(len(ids)), u @ y.ravel())
            / norm[ids]
        )
        bad = np.isin(ids, [4, 5]) & (beta < 0)
        if not bad.any():
            result[ids] = beta
            break
        ids = ids[~bad]
    return result


@dataclass
class Fit:
    regimes: Regimes
    voltage: float
    threshold: float
    coefficients: dict
    envelopes: tuple

    def predict(self, b):
        obs, base, x, wash = project(b, self.regimes, self.voltage)
        context = disturbance_design(b, self.regimes.global_body.model.rate)
        levels = [
            np.expm1(np.maximum(0, e.predict(z)))
            for e, z in zip(
                self.envelopes, (context, np.column_stack([context, wash])), strict=True
            )
        ]
        return (
            obs,
            {
                name: base + np.einsum("i,iwt->wt", coef, x[: len(coef)])
                for name, coef in self.coefficients.items()
            },
            wash > self.threshold,
            levels,
        )


def train(flight, session):
    mask = flight.groups % 5 < 3
    b = flight.blocks[:, mask]
    axis = flight.profile.axis
    fit = learn(b, flight.groups[mask], session, axis)
    m = fit.weighted.model
    regimes = local_models(b, fit, m, axis)
    reference = np.median(b[20])
    obs, base, x, wash = project(b, regimes, reference)
    coefficients = {
        name: ridge(x[:k], obs - base) if k else np.empty(0)
        for name, k in VARIANTS.items()
    }
    rms = np.sqrt(np.mean((obs - base) ** 2, axis=1))
    context = disturbance_design(b, m.rate)
    models = (envelope(context, rms), envelope(np.column_stack([context, wash]), rms))
    return Fit(regimes, reference, np.quantile(wash, 0.75), coefficients, models)
