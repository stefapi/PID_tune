"""Research model of coupled angular acceleration. No CHIRP or test gyro in features."""

from dataclasses import dataclass

import numpy as np
from airframe import Body, estimate, spectrum
from propulsion import identify

from pid_tune.blackbox.settings import AXES

VARIANTS = ("v4", "coupling", "aero", "combined")
TERMS = ("euler", "spin", "cross1", "cross2", "drag", "quadratic", "wake", "loading")


def smooth(values, rate, seconds):
    """Causal first-order filter restarted at each independent window."""
    a = 1 - np.exp(-1 / (rate * seconds))
    out = values.copy()
    for k in range(1, values.shape[-1]):
        out[..., k] = out[..., k - 1] + a * (values[..., k] - out[..., k - 1])
    return out


def features(j, omega, torque, spin, load, wake):
    """Angular rates in deg/s. Coefficients absorb the eRPM scale and signs."""
    k, l = (j + 1) % 3, (j + 2) % 3
    return np.stack(
        [
            np.deg2rad(omega[k]) * omega[l],
            (
                omega[1] * spin
                if j == 0
                else -omega[0] * spin
                if j == 1
                else np.zeros_like(spin)
            ),
            torque[k],
            torque[l],
            -omega[j] * load,
            -np.deg2rad(abs(omega[j])) * omega[j],
            omega[j] * (load - wake),
            torque[j] * (load - wake),
        ]
    )


def inputs(blocks, rate, signs):
    # Drive the offline proxies only with RC setpoints and rotor telemetry.
    rpm = blocks[10:14] / 1000
    omega = smooth(blocks[14:17], rate, 0.010)
    load = rpm.mean(0)
    wake = smooth(load, rate, 0.060)
    torque = np.einsum("jm,mwt->jwt", signs, rpm**2) / 4
    spin = np.einsum("m,mwt->wt", signs[2], rpm) / 4
    return omega, torque, spin, load, wake


def basis(blocks, body, signs, j):
    m = body.model
    values = features(j, *inputs(blocks, m.rate, signs))
    n = values.shape[-1]
    freq = np.fft.rfftfreq(n, 1 / m.rate)
    keep = (freq >= 5) & (freq <= 45)
    x = np.fft.rfft((values - values.mean(-1, keepdims=True)) * np.hanning(n))[
        ..., keep
    ]
    q = np.exp(-2j * np.pi * freq[keep] / m.rate)
    derivative = m.rate * (1 - q)
    x[2:4] *= q**m.delay
    x[7] *= q**m.delay
    return x * derivative / (derivative + m.damping)


def regression(x, residual, variant):
    """Regularised real regression of complex moments with dissipative drag."""
    weights = np.zeros(len(TERMS))
    if variant == "v4":
        return weights
    allowed = {"coupling": range(4), "aero": range(4, 8), "combined": range(8)}[variant]
    columns = [k for k in allowed if np.any(x[k])]
    while columns:
        a = x[columns].reshape(len(columns), -1)
        norm = np.linalg.norm(a, axis=1)
        a = a / norm[:, None]
        gram = (a.conj() @ a.T).real
        rhs = (a.conj() @ residual.ravel()).real
        coef = np.linalg.solve(gram + 0.25 * np.eye(len(columns)), rhs) / norm
        negative = [i for i, k in enumerate(columns) if k in (4, 5) and coef[i] < 0]
        if not negative:
            weights[columns] = coef
            break
        columns.pop(negative[0])
    # Exclude an unphysical cross-rate amplification for a rigid body.
    weights[0] = np.clip(weights[0], -1, 1)
    return weights


@dataclass(frozen=True)
class Fit:
    index: int
    body: Body
    signs: np.ndarray
    weights: np.ndarray

    def predict(self, blocks):
        obs = spectrum(blocks, self.body.model.rate)
        x = basis(blocks, self.body, self.signs, self.index)
        return self.body.predict(obs)[None] + np.einsum("vc,cwf->vwf", self.weights, x)

    def errors(self, blocks):
        target = spectrum(blocks, self.body.model.rate).acceleration
        if not np.any(target):
            raise ValueError("no excitation")
        return (abs(self.predict(blocks) - target) ** 2).sum((1, 2)) / (
            abs(target) ** 2
        ).sum()


def train(blocks, session, j, signs):
    base = identify(blocks[:14], session, AXES[j])
    if not np.array_equal(signs[j], base.signs):
        raise ValueError("inconsistent mixer")
    body = (
        Body.baseline(base)
        if j == 0
        else estimate(base, blocks[:14], AXES[j], asymmetric=j == 1, damping=j == 1)
    )
    obs = spectrum(blocks, base.rate)
    x = basis(blocks, body, signs, j)
    residual = obs.acceleration - body.predict(obs)
    return Fit(j, body, signs, np.stack([regression(x, residual, v) for v in VARIANTS]))


def disturbance_design(blocks, rate):
    """Window context, available without a gyroscope. Not a propwash detector."""
    load = blocks[10:14].mean(0) / 1000
    transient = load - smooth(load, rate, 0.060)
    command = blocks[14:17] / 100
    return np.column_stack(
        (
            load.mean(1),
            load.std(1),
            np.maximum(-transient, 0).max(1),
            np.maximum(transient, 0).max(1),
            np.sqrt((command**2).mean((0, 2))),
            np.sqrt((np.diff(command, axis=-1) ** 2).mean((0, 2))),
        )
    )


def disturbance_rms(fit, blocks):
    """Unexplained band energy per variant and window, in angular acceleration units."""
    s = spectrum(blocks, fit.body.model.rate)
    residual = s.acceleration - fit.predict(blocks)
    n = blocks.shape[-1]
    return np.sqrt(2 * (abs(residual) ** 2).sum(-1) / (n * (np.hanning(n) ** 2).sum()))


@dataclass(frozen=True)
class Envelope:
    center: np.ndarray
    scale: np.ndarray
    mean: np.ndarray
    weights: np.ndarray

    def predict(self, x):
        standardized = np.clip((x - self.center) / self.scale, -4, 4)
        return self.mean + standardized @ self.weights


def envelope(x, amplitude):
    """Regularised regression of log residual RMS, no assumption of independent samples."""
    center = x.mean(0)
    scale = np.maximum(1e-8, x.std(0))
    z = np.clip((x - center) / scale, -4, 4)
    y = np.log1p(amplitude)
    mean = y.mean(axis=0)
    w = np.linalg.solve(z.T @ z + 0.25 * len(z) * np.eye(z.shape[1]), z.T @ (y - mean))
    return Envelope(center, scale, mean, w)


def simulate(fits, blocks):
    """Four variants driven by the same measured collective and F, all three rates simulated."""
    if len(fits) != 3 or len(blocks) != 3:
        raise ValueError("three axes required")
    models = [f.body.model for f in fits]
    rate = models[0].rate
    signs = fits[0].signs
    if any(
        f.index != j or not np.array_equal(f.signs, signs) or f.body.model.rate != rate
        for j, f in enumerate(fits)
    ):
        raise ValueError("incompatible axes")
    if len({m.alphas for m in models}) != 1:
        raise ValueError("incompatible D filters")

    def vector(values):
        return np.asarray(values)[:, None, None]

    mix = vector([m.mix for m in models])
    delay = np.array([m.delay for m in models])
    damping = vector([m.damping for m in models])
    pole = np.exp(-1 / (rate * vector([m.tau for m in models])))
    gains = vector([m.rotor for m in models])
    gain = vector([m.acceleration for m in models])
    lead = vector([m.lead for m in models])
    kp, ki, kd = np.array([m.pid for m in models]).T[:, :, None, None]
    coeff = np.stack([f.weights for f in fits])
    delayed_coeff = coeff.copy()
    coeff[:, :, [2, 3, 7]] = 0
    r, y, _, initial, _, ff = (np.stack([b[k] for b in blocks]) for k in range(6))
    collective = blocks[0][6:10].mean(0)
    load = blocks[0][10:14].mean(0) / 1000
    if not np.all(np.isfinite(load) & (load > 0)) or min(delay) < 1:
        raise ValueError("invalid load or delay")
    wake = smooth(load, rate, 0.060)
    shape = (3, len(VARIANTS), r.shape[1])
    speed = np.broadcast_to(y[:, None, :, 0], shape).copy()
    integral = np.broadcast_to(initial[:, None, :, 0], shape).copy()
    rotor = np.zeros(shape)
    states = np.zeros((len(models[0].alphas), *shape))
    history = np.zeros((delay.max(), *shape))
    result = np.empty((*shape, r.shape[-1]))
    clipping = np.empty((*shape[1:], r.shape[-1]), bool)
    axes = np.arange(3)
    for k in range(r.shape[-1]):
        slot = k % len(history)
        delayed = history[(k - delay) % len(history), axes]
        # Rotor spin is linearised at the observed collective speed.
        spin = rotor[2] / (2 * load[:, k])
        extra = np.stack(
            [
                np.einsum(
                    "vc,cvw->vw",
                    coeff[j],
                    features(j, speed, rotor, spin, load[:, k], wake[:, k]),
                )
                for j in range(3)
            ]
        )
        acc = (delayed + extra - damping * speed) / (1 + damping / rate)
        speed += acc / rate
        result[..., k] = speed
        filtered = acc
        for alpha, state in zip(models[0].alphas, states, strict=True):
            state += alpha * (filtered - state)
            filtered = state
        e = r[:, None, :, k] - speed
        integral += ki * e / rate
        u = kp * e + integral - kd * filtered + ff[:, None, :, k]
        motors = collective[:, k] + np.einsum("jm,jvw->mvw", signs, mix * u)
        limited = np.clip(motors, 0, 100)
        clipping[..., k] = np.any(limited != motors, axis=0)
        drive = np.einsum("jm,mvw->jvw", signs, limited) / 4
        change = (1 - pole) * (gains * drive - rotor)
        rotor += change
        history[slot] = gain * (rotor + lead * rate * change)
        # Apply the receiving axis delay to the three rotor-driven terms.
        for j, c in enumerate(delayed_coeff):
            history[slot, j] += (
                c[:, 2, None] * rotor[(j + 1) % 3]
                + c[:, 3, None] * rotor[(j + 2) % 3]
                + c[:, 7, None] * rotor[j] * (load[:, k] - wake[:, k])
            )
    return result, clipping
