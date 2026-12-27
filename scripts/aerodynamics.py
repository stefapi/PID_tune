"""V23. Separate yaw reaction and lagged aerodynamic residuals."""

from dataclasses import dataclass

import numpy as np
from physical import Physical, Plant, centered, moment, signals, voltage
from study_quad import allowed


def features(gyro, throttle, rpm, change):
    # Proxies for damping, collective transients and cross-axis rotations.
    return np.stack(
        (
            gyro,
            gyro * throttle,
            gyro * rpm,
            gyro * change,
            gyro * abs(gyro),
            np.roll(gyro, 1, axis=0) * np.roll(gyro, 2, axis=0),
        )
    )


def design(b, rate, stride, cap=None):
    h = round(0.01 * rate)
    k = np.arange(round(0.008 * rate), b.shape[-1] - h, stride)
    rpm = b[10:14].mean(0) / 1000
    past = np.maximum(0, np.arange(rpm.shape[-1]) - h)
    gyro = (
        b[21:24]
        if cap is None
        else np.clip(b[21:24], -cap[:, None, None], cap[:, None, None])
    )
    raw = features(gyro, b[20] / 100, rpm, rpm - rpm[:, past])
    # For y[k+h]-y[k], average features from k-h+1 through k inclusive.
    total = np.cumsum(raw, axis=-1)
    prior = np.where(k >= h, total[..., np.maximum(0, k - h)], (k - h) * raw[..., :1])
    return np.stack([centered(x) for x in (total[..., k] - prior) / h])


def components(m, b, rate, stride=1):
    v = voltage(b, m.reference)
    rpm = b[10:14] / 1000
    torque = np.stack(
        [
            moment(m.signs, rpm, v, p, e)[j]
            for j, (p, e) in enumerate(zip(m.powers, m.exponents, strict=True))
        ]
    )
    avg, d, y = signals(torque, b[21:24], rate, m.delays, stride)
    spin = (m.signs[2] @ rpm.reshape(4, -1)).reshape(rpm.shape[1:]) / 4
    return avg, d, y, spin


def reaction(spin, rate, delay, stride=1):
    h = round(0.01 * rate)
    k = np.arange(round(0.008 * rate), spin.shape[1] - h, stride) - delay
    x = (spin[:, k + h] - spin[:, k]) * rate / h
    return (x - x.mean(1, keepdims=True)).ravel()


def yaw_fit(a, spin, y, rate, stride):
    # Nonnegative least squares on two columns including boundary solutions.
    trials = []
    for delay in range(1, round(rate * 0.008) + 1):
        d = reaction(spin, rate, delay, stride)
        x = np.column_stack((a, d))
        coeff = np.linalg.lstsq(x, y, rcond=None)[0]
        for c in (
            coeff,
            [max(0, a @ y / max(a @ a, 1e-12)), 0],
            [0, max(0, d @ y / max(d @ d, 1e-12))],
        ):
            if min(c) >= 0:
                trials.append((np.mean((y - x @ c) ** 2), delay, *c))
    return min(trials)[1:]


def ridge(x, y):
    # Shrink correlated context terms after scaling them to the same energy.
    scales = np.maximum(np.linalg.norm(x, axis=1), 1e-8)
    z = x / scales[:, None]
    return np.linalg.solve(z @ z.T + 0.25 * np.eye(len(z)), z @ y) / scales


@dataclass
class Aero(Physical):
    yaw_delay: int
    yaw_gain: float
    inertia: float
    weights: np.ndarray
    cap: np.ndarray

    @classmethod
    def learn(cls, m, b, rate):
        stride = 5
        a, _, y, spin = components(m, b, rate, stride)
        delay, g, l = yaw_fit(a[2], spin, y[2], rate, stride)
        residual = y - m.gains[0, :, None] * a
        residual[2] = y[2] - g * a[2] - l * reaction(spin, rate, delay, stride)
        x = design(b, rate, stride)
        weights = np.array([ridge(x[:, j], residual[j]) for j in range(3)])
        return cls(
            **vars(m),
            yaw_delay=delay,
            yaw_gain=g,
            inertia=l,
            weights=weights,
            cap=abs(b[21:24]).max((1, 2)),
        )

    def evaluate(self, b, rate):
        x = design(b, rate, 1, self.cap)
        a, d, y, spin = components(self, b, rate)
        base = self.gains[0, :, None] * a + self.gains[1, :, None] * d
        yaw = base.copy()
        yaw[2] = self.yaw_gain * a[2] + self.inertia * reaction(
            spin, rate, self.yaw_delay
        )
        correction = np.einsum("af,fan->an", self.weights, x)
        return np.array(
            [
                1 - ((y - p) ** 2).sum(1) / np.maximum((y**2).sum(1), 1e-12)
                for p in (base, yaw, yaw + correction)
            ]
        )

    def plant(self, b, count, rate):
        return AeroPlant(self, b, count, rate)


class AeroPlant(Plant):
    def __init__(self, body, b, count, rate):
        super().__init__(body, b, count, rate)
        self.b = b
        self.h = round(0.01 * rate)
        n = count * b.shape[1]
        self.context = np.zeros((self.h, 3, n))
        self.collective = np.zeros((self.h, n))
        self.spin = np.zeros(n)
        self.reaction = np.zeros((body.yaw_delay + 1, n))
        self.gain = body.gains[0].copy()
        self.gain[2] = body.yaw_gain
        self.mean = self.rpm.mean(0)

    def step(self, k, new, old, gyro_delta):
        m = self.body
        # A feature measured at k affects the gyro increment ending at k+h.
        slot = k % self.h
        recorded = np.tile(self.mean[:, k], self.count)
        delta = (
            np.maximum(0, np.tile(self.rpm[:, :, k], self.count) + self.drpm).mean(0)
            - recorded
        )
        change = recorded - np.tile(self.mean[:, max(0, k - self.h)], self.count)
        gyro = np.tile(self.b[21:24, :, k], self.count)
        throttle = np.tile(self.b[20, :, k], self.count) / 100
        # Only the residual model is bounded. Keep the actual simulated rate for scoring.
        cap = m.cap[:, None]
        x = features(
            np.clip(gyro + gyro_delta, -cap, cap),
            throttle,
            recorded + delta,
            change + delta - self.collective[slot],
        )
        x -= features(np.clip(gyro, -cap, cap), throttle, recorded, change)
        self.collective[slot] = delta
        self.context[slot] = np.einsum("af,fan->an", m.weights, x)
        rpm, speed, t = self.advance(k, new, old)
        torque = (
            np.array(
                [
                    s @ (speed**p - rpm**p)
                    for s, p in zip(m.signs, m.powers, strict=True)
                ]
            )
            / 4
        )
        torque *= np.tile(self.v[:, t], self.count) ** m.exponents[:, None]
        self.acc[k % len(self.acc)] = self.gain[:, None] * torque
        spin = m.signs[2] @ (speed - rpm) / 4
        self.reaction[k % len(self.reaction)] = (
            m.inertia * (spin - self.spin) * self.rate
        )
        self.spin = spin
        out = self.acc[(k - m.delays) % len(self.acc), np.arange(3)]
        out[2] += self.reaction[(k - m.yaw_delay) % len(self.reaction)]
        return out + self.context[(k + 1) % self.h]


def probabilities(errors):
    """Model mass within each source from relative validation losses."""
    errors = np.asarray(errors, float)
    if errors.ndim != 2 or not np.isfinite(errors).all() or np.any(errors < 0):
        raise ValueError("invalid calibration")
    relative = errors / np.maximum(np.median(errors, axis=0), 1e-9)
    loss = relative.mean(1)
    w = np.exp(-(loss - loss.min()) / 0.1)
    return w / w.sum()


def decision(scores, weights):
    # Each source must pass independently. Never hide a severe loss in the mean.
    probability = []
    expected = []
    for results, w in zip(scores, weights, strict=True):
        values = np.array(results)
        passed = np.array([allowed(r) for r in results])
        probability.append(w @ passed)
        expected.append(w @ values[:, :, 3])
    all_values = np.concatenate(scores)
    p = np.min(probability, axis=0)
    utility = np.mean(expected, axis=0)
    ok = (p >= 0.75 - 1e-12) & (utility >= 0.1) & np.isfinite(all_values).all((0, 2))
    ok &= (all_values[:, :, :3].min((0, 2)) >= -4) & (all_values[:, :, 4].max(0) <= 4)
    ok[0] = False
    j = int(np.argmax(np.where(ok, utility, -np.inf))) if ok.any() else 0
    return j, p, utility
