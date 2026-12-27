"""V25. Spectral motor identification, causal Kalman state and frozen residuals."""

from dataclasses import dataclass, replace

import numpy as np
from forecast import HORIZONS, Feedback, ridge
from study_coupled import mixer


def project(signs, commands):
    return (signs @ commands.reshape(4, -1)).reshape(3, *commands.shape[1:]) / 4


def spectrum(u, y, rate):
    """H1 of angular acceleration. A command at k drives the increment ending at k+1."""
    n = u.shape[-1] - 1
    hz = np.fft.rfftfreq(n, 1 / rate)
    keep = (hz >= 5) & (hz <= 80)

    def fft(x):
        return np.fft.rfft((x - x.mean(-1, keepdims=True)) * np.hanning(n))[..., keep]

    x = fft(u[..., :-1])
    z = fft(np.diff(y, axis=-1) * rate)
    power = (abs(x) ** 2).sum(1)
    cross = (x.conj() * z).sum(1)
    energy = (abs(z) ** 2).sum(1)
    if np.any(power.sum(1) < 1e-10):
        raise ValueError("unexcited motor axis")
    return (
        hz[keep],
        cross / np.maximum(power, 1e-12),
        np.clip(abs(cross) ** 2 / np.maximum(power * energy, 1e-12), 0, 1),
        power,
    )


def fit_axis(hz, observed, coherence, power, rate, yaw):
    """Fit complex values directly to avoid phase unwrapping."""
    q = np.exp(-2j * np.pi * hz / rate)
    w = coherence**2 * np.sqrt(power / power.max())
    if w.sum() < 1e-6:
        raise ValueError("insufficient spectral support")
    poles = np.exp(-1000 / (rate * np.arange(2, 161, 2)))
    delays = np.arange(round(0.008 * rate) + 1)
    x = (1 - poles[:, None]) / (1 - poles[:, None] * q)
    x = (q[None, None, :] ** delays[:, None, None] * x).reshape(-1, len(q))

    def dot(a, b):
        return (a.conj() * b * w).real.sum(-1)

    xx = dot(x, x)
    xy = dot(x, observed)
    gain = np.maximum(0, xy / xx)
    lead = np.zeros_like(gain)
    if yaw:
        dx = x * (1 - q) * rate
        dd = dot(dx, dx)
        xd = dot(x, dx)
        dy = dot(dx, observed)
        det = xx * dd - xd**2
        g = (xy * dd - xd * dy) / det
        l = (xx * dy - xd * xy) / det
        valid = (g > 0) & (l > 0)
        gain[valid] = g[valid]
        lead[valid] = l[valid]
        x = gain[:, None] * x + lead[:, None] * dx
    else:
        x = gain[:, None] * x
    loss = dot(x - observed, x - observed)
    i = np.argmin(loss)
    if gain[i] <= 0:
        raise ValueError("nonpositive acceleration gain")
    lag, t = np.unravel_index(i, (len(delays), len(poles)))
    return poles[t], delays[lag], gain[i], lead[i] / gain[i], x[i]


def kalman(A, Q, R):
    """Steady state with gyro as the only measurement. Joseph covariance update."""
    eye = np.broadcast_to(np.eye(3), A.shape)
    cov = Q.copy()
    for _ in range(2000):
        prior = A @ cov @ A.transpose(0, 2, 1) + Q
        K = prior[:, :, 0] / (prior[:, 0, 0] + R)[:, None]
        update = eye.copy()
        update[:, :, 0] -= K
        new = (
            update @ prior @ update.transpose(0, 2, 1)
            + R[:, None, None] * K[:, :, None] * K[:, None, :]
        )
        if np.allclose(new, cov, rtol=1e-9, atol=1e-10):
            return K
        cov = new
    raise ValueError("Kalman covariance failed to converge")


@dataclass
class Plant:
    signs: np.ndarray
    pole: np.ndarray
    delay: np.ndarray
    gain: np.ndarray
    lead: np.ndarray
    decay: float
    K: np.ndarray
    rate: float
    coupling: np.ndarray | None = None

    @classmethod
    def fit(cls, b, rate):
        signs = mixer(b)
        u = project(signs, b[6:10])
        gyro = b[21:24]
        hz, obs, coh, power = spectrum(u, gyro, rate)
        fits = [fit_axis(hz, obs[j], coh[j], power[j], rate, j == 2) for j in range(3)]
        return cls.from_fit(signs, gyro, rate, fits), (
            hz,
            obs,
            coh,
            np.array([a[4] for a in fits]),
        )

    @classmethod
    def from_fit(cls, signs, gyro, rate, fits, coupling=None):
        pole, delay, gain, lead, _ = map(np.array, zip(*fits, strict=True))
        decay = np.exp(-1 / (0.02 * rate))
        # State [angular speed, filtered motor acceleration, external acceleration].
        A = np.zeros((3, 3, 3))
        A[:, 0, 0] = 1
        A[:, 0, 1] = pole / rate + lead * (pole - 1)
        A[:, 0, 2] = 1 / rate
        A[:, 1, 1] = pole
        A[:, 2, 2] = decay
        # White gyro noise contributes six times its variance to second differences.
        noise = np.median(abs(np.diff(gyro, n=2, axis=-1)), axis=(1, 2)) / (
            0.67449 * np.sqrt(6)
        )
        R = np.maximum(noise, 0.5) ** 2
        scale = np.sqrt(np.mean(np.diff(gyro, axis=-1) ** 2, axis=(1, 2))) * rate
        Q = np.zeros_like(A)
        Q[:, 0, 0] = R * 0.02
        Q[:, 1, 1] = (scale * 0.03) ** 2
        Q[:, 2, 2] = (scale * 0.06) ** 2
        return cls(
            signs, pole, delay, gain, lead, decay, kalman(A, Q, R), rate, coupling
        )

    def commands(self, commands):
        # Keep mixer geometry separate from the fitted dynamic coupling.
        mapping = self.signs if self.coupling is None else self.coupling @ self.signs
        return project(mapping, commands)

    def advance(self, z, d, u):
        motor = (
            self.pole[:, None] * z + (1 - self.pole[:, None]) * self.gain[:, None] * u
        )
        increment = motor / self.rate + self.lead[:, None] * (motor - z) + d / self.rate
        return motor, d * self.decay, increment

    def observe(self, b, k):
        gyro = b[21:24]
        u = self.commands(b[6:10])
        speed = gyro[:, :, 0].copy()
        z = np.zeros_like(speed)
        d = np.zeros_like(speed)
        raw = np.zeros_like(speed)
        states = []
        for t in range(1, k[-1] + 1):
            cmd = u[np.arange(3), :, np.maximum(0, t - 1 - self.delay)]
            raw, _, _ = self.advance(raw, d, cmd)
            z, d, inc = self.advance(z, d, cmd)
            speed += inc
            innovation = gyro[:, :, t] - speed
            speed += self.K[:, 0, None] * innovation
            z += self.K[:, 1, None] * innovation
            d += self.K[:, 2, None] * innovation
            if t == k[len(states)]:
                states.append(np.stack((raw, speed, z, d)))
        return np.stack(states, -1).reshape(4, 3, -1)

    def predict(self, f, b, k, state, observed=True):
        n = b.shape[1] * len(k)

        def at(x, t):
            return x[..., k + t].reshape(*x.shape[:-2], n)

        y0 = at(b[21:24], 0)
        raw, y, z, d = state
        if not observed:
            y, z, d = y0, raw, np.zeros_like(raw)
        control = Feedback(f, self.signs, b, at)
        u = self.commands(b[6:10])
        depth = max(self.delay) + 1
        ring = np.empty((depth, 3, n))
        for t in range(1 - depth, 1):
            ring[t % depth] = at(u, t)
        horizons = [round(ms * f.rate / 1000) for ms in HORIZONS]
        out = []
        for t in range(1, horizons[-1] + 1):
            z, d, delta = self.advance(
                z, d, ring[(t - 1 - self.delay) % depth, np.arange(3)]
            )
            y = y + delta
            ring[t % depth] = self.commands(control.command(y, delta * f.rate))
            if t in horizons:
                out.append(y - y0)
        return np.stack(out)


def origins(b, rate):
    return np.arange(
        max(5 * round(0.02 * rate), round(0.1 * rate)),
        b.shape[-1] - round(0.05 * rate),
        round(0.005 * rate),
    )


def inputs(b, k, rate, state, nominal):
    # All features, including the nominal projection, are fixed before PID perturbations.
    step = round(rate * 0.005)
    gyro = b[21:24]
    sp = b[14:17]
    y = gyro[:, :, k]
    x = np.stack(
        (
            sp[:, :, k] - y,
            sp[:, :, k] - sp[:, :, k - step],
            sp[:, :, k] - sp[:, :, k - 4 * step],
            y - gyro[:, :, k - step],
            y - gyro[:, :, k - 4 * step],
            b[17:20][:, :, k],
            b[24:27][:, :, k],
            b[27:30][:, :, k],
            y,
        )
    )
    return np.concatenate((x.reshape(len(x), 3, -1), state[2:], nominal))


def labels(b, k, rate):
    gyro = b[21:24]
    return np.stack(
        [gyro[:, :, k + round(ms * rate / 1000)] - gyro[:, :, k] for ms in HORIZONS]
    ).reshape(len(HORIZONS), 3, -1)


@dataclass
class Hybrid:
    plant: Plant
    weights: np.ndarray

    @classmethod
    def fit(cls, f):
        b = f.b[:, f.groups % 5 < 3]
        p, fr = Plant.fit(b, f.rate)
        return cls.calibrate(f, b, p), fr

    @classmethod
    def calibrate(cls, f, b, p):
        k = origins(b, f.rate)
        state = p.observe(b, k)
        nominal = p.predict(f, b, k, state)
        x = inputs(b, k, f.rate, state, nominal)
        residual = labels(b, k, f.rate) - nominal
        weights = np.stack([ridge(x[:, j], residual[:, j], 0.05) for j in range(3)])
        return cls(p, weights)

    def forecast(self, f, b, k):
        state = self.plant.observe(b, k)
        raw = self.plant.predict(f, b, k, state, False)
        nominal = self.plant.predict(f, b, k, state)
        x = inputs(b, k, f.rate, state, nominal)
        adjustment = np.einsum("ahf,fan->han", self.weights, x)
        return Forecast(self.plant, f, b, k, state, raw, nominal, adjustment)


@dataclass
class Forecast:
    """One observed trajectory, one residual, many hypothetical controllers."""

    plant: Plant
    flight: object
    blocks: np.ndarray
    origins: np.ndarray
    state: np.ndarray
    spectral: np.ndarray
    nominal: np.ndarray
    residual: np.ndarray

    @property
    def hybrid(self):
        return self.nominal + self.residual

    def variant(self, pid):
        if (
            pid.shape != self.flight.pid.shape
            or not np.isfinite(pid).all()
            or np.any(pid < 0)
        ):
            raise ValueError("invalid PID")
        physical = self.plant.predict(
            replace(self.flight, pid=pid), self.blocks, self.origins, self.state
        )
        return physical, physical + self.residual
