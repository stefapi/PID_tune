"""V24. Causal multi-horizon gyro prediction for an independent PID eligibility check."""

from dataclasses import dataclass

import numpy as np
from aerodynamics import features
from quad import alpha, filters, mix, schedules
from windup import Replay

HORIZONS = (5, 10, 20, 50)
REGIMES = ("steady", "accelerating", "braking", "fast", "wash_proxy")
METHODS = (
    "hold",
    "open_loop",
    "physics",
    "signals",
    "global",
    "local",
    "adaptive",
    "combined",
)


def classify(b, k, rate):
    """Use only the last 100 ms. The wash label is a proxy, not ground truth."""
    y = b[21:24]
    t = b[20]

    def norm(x):
        return np.linalg.norm(x, axis=0)

    speed = norm(y[:, :, k])
    h = round(rate * 0.02)
    change = speed - norm(y[:, :, k - h])
    throttle = t[:, k] - t[:, k - h]
    drop = np.maximum.reduce([t[:, k - i * h] for i in range(1, 6)]) - t[:, k]
    d = round(0.0025 * rate)
    jitter = np.sqrt(
        np.mean(
            [
                norm(
                    y[:, :, k - i * d]
                    - 2 * y[:, :, k - (i + 1) * d]
                    + y[:, :, k - (i + 2) * d]
                )
                ** 2
                for i in range(4)
            ],
            axis=0,
        )
    )
    wash = (drop >= 5) & (jitter >= 4) & (speed < 200)
    return np.select(
        [
            wash,
            speed >= 200,
            (change <= -8) | ((abs(change) < 8) & (throttle <= -2)),
            (change >= 8) | (throttle >= 2),
        ],
        [4, 3, 2, 1],
        default=0,
    )


class Feedback:
    """Hold pilot inputs, not motor outputs. Gains and idle are frozen at the origin."""

    def __init__(self, f, signs, b, at):
        self.rate = f.rate
        self.signs = signs
        self.sp = at(b[14:17], 0)
        self.integral = at(b[24:27], 0).copy()
        self.limits = np.array(f.ctrl.limits)[:, None]
        self.ilim = self.limits * float(f.h["iterm_windup"]) / 100
        state = Replay(f.ctrl, b, f.rate, signs)
        self.thrust = f.ctrl.config.thrust
        self.idle = at(state.idle, 0)
        self.collective = at(state.raw.mean(0), 0)
        p, i, d = f.pid.T[:, :, None]
        pf, ag, tpa = schedules(f.h, b, f.rate)
        self.kp = 0.032029 * p * at(pf, 0)
        self.ki = (0.244381 * i * np.array([1, 1, 2.5])[:, None] + at(ag, 0)) / f.rate
        self.kd = 0.000529 * d * at(tpa, 0)
        self.relax = np.ones_like(self.sp)
        self.relax[0] = at(state.relax, 0)
        self.relax[1] = at(
            f.ctrl.histories(np.concatenate((b[15:16], b[1:14])), f.rate)[1], 0
        )
        self.stages = [
            (
                alpha(hz * [0, 1, 1.553774, 1.961459][order], f.rate),
                np.zeros_like(self.sp),
            )
            for hz, order in filters(f.h)
            for _ in range(order)
        ]
        for t in range(1 - round(0.02 * f.rate), 1):
            self.filter((at(b[21:24], t) - at(b[21:24], t - 1)) * f.rate)

    def filter(self, acc):
        for a, z in self.stages:
            z += a * (acc - z)
            acc = z
        return acc

    def command(self, y, acc):
        err = self.sp - y
        self.integral = np.clip(
            self.integral + self.ki * self.relax * err, -self.ilim, self.ilim
        )
        pid = self.kp * err + self.integral - self.kd * self.filter(acc)
        return mix(
            self.signs, pid, self.limits, self.collective, self.idle, self.thrust
        )[0]


def rollout(m, b, k, rate, flight=None):
    """Propagate the physical state holding commands, voltage and throttle at origin."""
    horizons = [round(rate * t / 1000) for t in HORIZONS]
    h = round(rate * 0.01)
    n = b.shape[1] * len(k)

    def at(x, t):
        return x[..., k + t].reshape(*x.shape[:-2], n)

    drive = m.motors
    v = at(b[36], 0) / m.reference if m.reference is not None else np.ones(n)
    if np.any(v <= 0):
        raise ValueError("invalid voltage")
    y0 = at(b[21:24], 0)
    y = y0.copy()
    rpm = at(b[10:14], 0) / 1000
    gains = m.gains[0].copy()
    gains[2] = m.yaw_gain
    delays = m.delays
    lag = max(max(delays), m.yaw_delay)
    torques = np.empty((lag + 1, 3, n))
    spin = np.empty((lag + 2, n))
    context = np.empty((h, 3, n))
    mean = np.empty((h + 1, n))

    def store_torque(t, r, volts):
        for j, (s, p, e) in enumerate(zip(m.signs, m.powers, m.exponents, strict=True)):
            torques[t % len(torques), j] = (s @ (r**p)) * (volts**e) / 4
        spin[t % len(spin)] = m.signs[2] @ r / 4

    def store_context(t, g, gas, r):
        mean[t % len(mean)] = r
        cap = m.cap[:, None]
        x = features(np.clip(g, -cap, cap), gas, r, r - mean[(t - h) % len(mean)])
        context[t % h] = np.einsum("af,fan->an", m.weights, x)

    for t in range(-lag, 1):
        store_torque(
            t,
            at(b[10:14], t) / 1000,
            at(b[36], t) / m.reference if m.reference is not None else v,
        )
    for t in range(-2 * h + 1, 1):
        r = at(b[10:14], t).mean(0) / 1000
        if t <= -h:
            mean[t % len(mean)] = r
        else:
            store_context(t, at(b[21:24], t), at(b[20], t) / 100, r)
    commands = at(b[6:10], 0)
    equilibrium = drive.equilibrium(commands, v)
    control = Feedback(flight, m.signs, b, at) if flight is not None else None
    depth = int(drive.delay.max()) + 1
    ring = np.empty((depth, 4, n))
    for j in range(1 - depth, 1):
        ring[j % depth] = drive.equilibrium(
            at(b[6:10], j), at(b[36], j) / m.reference if m.reference is not None else v
        )
    gas = at(b[20], 0) / 100
    predictions = []
    for t in range(1, horizons[-1] + 1):
        acc = gains[:, None] * torques[(t - delays) % len(torques), np.arange(3)]
        i = t - m.yaw_delay
        acc[2] += m.inertia * rate * (spin[i % len(spin)] - spin[(i - 1) % len(spin)])
        acc += context[t % h]
        y += acc / rate
        if t in horizons:
            predictions.append(y - y0)
        target = ring[(t - 1 - drive.delay) % depth, np.arange(4)]
        ring[t % depth] = (
            drive.equilibrium(control.command(y, acc), v) if control else equilibrium
        )
        rpm = np.maximum(0, rpm + (1 - drive.pole[:, None]) * (target - rpm))
        store_torque(t, rpm, v)
        store_context(t, y, gas, rpm.mean(0))
    return np.array(predictions)


def innovations(gyro, forecast, step_seconds):
    """Update after the preceding 5 ms forecast matures. Reset at each window."""
    residual = np.zeros_like(forecast)
    residual[:, :, 1:] = np.diff(gyro, axis=2) - forecast[:, :, :-1]
    result = [residual]
    for tau in (0.015, 0.060):
        alpha = 1 - np.exp(-step_seconds / tau)
        smooth = np.zeros_like(residual)
        for t in range(1, residual.shape[-1]):
            smooth[:, :, t] = smooth[:, :, t - 1] + alpha * (
                residual[:, :, t] - smooth[:, :, t - 1]
            )
        result.append(smooth)
    return np.stack(result)


@dataclass
class Samples:
    regime: np.ndarray
    groups: np.ndarray
    open_loop: np.ndarray
    physics: np.ndarray
    inputs: np.ndarray
    residual: np.ndarray
    target: np.ndarray


def samples(f, m, mask):
    b = f.b[:, mask]
    step = round(f.rate * 0.005)
    k = np.arange(
        max(5 * round(0.02 * f.rate), round(0.1 * f.rate)),
        b.shape[-1] - round(0.05 * f.rate),
        step,
    )
    physics = rollout(m, b, k, f.rate, f)
    gyro = b[21:24]
    y = gyro[:, :, k]
    r = b[14:17]
    x = np.stack(
        (
            r[:, :, k] - y,
            r[:, :, k] - r[:, :, k - step],
            r[:, :, k] - r[:, :, k - 4 * step],
            y - gyro[:, :, k - step],
            y - gyro[:, :, k - 4 * step],
            b[17:20][:, :, k],
            b[24:27][:, :, k],
            b[27:30][:, :, k],
            y,
        )
    )
    residual = innovations(y, physics[0].reshape(y.shape), step / f.rate)
    # Future observations are labels only.
    target = np.stack(
        [gyro[:, :, k + round(ms * f.rate / 1000)] - y for ms in HORIZONS]
    )
    return Samples(
        classify(b, k, f.rate).ravel(),
        np.repeat(f.groups[mask], len(k)),
        rollout(m, b, k, f.rate),
        physics,
        x.reshape(len(x), 3, -1),
        residual.reshape(len(residual), 3, -1),
        target.reshape(len(HORIZONS), 3, -1),
    )


def ridge(x, y, penalty):
    scale = np.maximum(np.linalg.norm(x, axis=1), 1e-8)
    z = x / scale[:, None]
    return np.linalg.solve(z @ z.T + penalty * np.eye(len(z)), z @ y.T).T / scale


def matrix(s, axis):
    return np.vstack((s.inputs[:, axis], s.physics[:, axis]))


@dataclass
class Predictor:
    signals: np.ndarray
    common: np.ndarray
    local: np.ndarray
    adaptive: np.ndarray
    support: np.ndarray

    @classmethod
    def fit(cls, s):
        support = np.array(
            [
                np.sum(s.regime == j) >= 100
                and len(np.unique(s.groups[s.regime == j])) >= 3
                for j in range(len(REGIMES))
            ]
        )
        signals = []
        common = []
        local = []
        adaptive = []
        for a in range(3):
            x = matrix(s, a)
            signals.append(ridge(s.inputs[:, a], s.target[:, a], 0.03))
            coef = ridge(x, s.target[:, a], 0.03)
            common.append(coef)
            err = s.target[:, a] - coef @ x
            adj = np.zeros((len(REGIMES), *coef.shape))
            for j in np.flatnonzero(support):
                mask = s.regime == j
                adj[j] = ridge(x[:, mask], err[:, mask], 0.4)
            local.append(adj)
            adaptive.append(ridge(s.residual[:, a], err, 0.1))
        return cls(
            np.array(signals),
            np.array(common),
            np.array(local),
            np.array(adaptive),
            support,
        )

    def predict(self, s):
        out = np.zeros((len(METHODS), *s.physics.shape))
        out[1] = s.open_loop
        out[2] = s.physics
        for a in range(3):
            x = matrix(s, a)
            base = self.common[a] @ x
            correction = np.zeros_like(base)
            for j in np.flatnonzero(self.support):
                mask = s.regime == j
                correction[:, mask] = self.local[a, j] @ x[:, mask]
            update = self.adaptive[a] @ s.residual[:, a]
            out[3, :, a] = self.signals[a] @ s.inputs[:, a]
            out[4:, :, a] = [
                base,
                base + correction,
                base + update,
                base + correction + update,
            ]
        return out
