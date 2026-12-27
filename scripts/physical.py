"""V22. Conditional motor equilibrium, signed rotor moments and causal delays."""

from dataclasses import dataclass

import numpy as np
from study_coupled import mixer


def voltage(b, reference):
    if reference is None:
        return np.ones_like(b[0])
    if len(b) <= 36 or not np.all(b[36] > 0):
        raise ValueError("missing battery voltage")
    return b[36] / reference


def segments(x, starts, length):
    return x[..., starts[:, None] + np.arange(length)].reshape(-1, length)


@dataclass
class Drive:
    pole: np.ndarray
    slope: np.ndarray
    intercept: np.ndarray
    curvature: np.ndarray
    exponent: np.ndarray
    delay: np.ndarray

    def equilibrium(self, u, v):
        c = self.curvature[:, None]
        return (
            self.intercept[:, None]
            + self.slope[:, None] * u / (1 + c * u) * v ** self.exponent[:, None]
        )

    @classmethod
    def fit(cls, b, v, rate, use_voltage, *, linear=False):
        # A common set of prediction origins for all delays and time constants.
        length = round(0.02 * rate)
        history = round(0.004 * rate)
        starts = np.arange(history, b.shape[-1] - length, length)
        poles = np.exp(-1000 / (rate * np.arange(2, 161, 2)))
        weights = (1 - poles[:, None]) * poles[:, None] ** np.arange(length - 1, -1, -1)
        mass = weights.sum(1)
        result = []
        for j in range(4):
            rpm = b[10 + j] / 1000
            initial = rpm[:, starts].ravel()
            target = (
                rpm[:, starts + length].ravel()[:, None]
                - initial[:, None] * poles**length
            )
            centered = target - target.mean(0)
            yy = (centered**2).sum(0)

            def trial(delay, c, exp, j=j, centered=centered, yy=yy, target=target):
                u = segments(b[6 + j], starts - delay, length)
                x = u / (1 + c * u)
                if exp:
                    x *= segments(v, starts - delay, length) ** exp
                design = x @ weights.T
                xc = design - design.mean(0)
                den = (xc**2).sum(0)
                cross = (xc * centered).sum(0)
                slope = np.divide(
                    cross, den, out=np.zeros_like(cross), where=den > 1e-10
                )
                loss = np.where(slope > 0, yy - cross * slope, np.inf)
                i = loss.argmin()
                offset = (target[:, i] - design[:, i] * slope[i]).mean() / mass[i]
                return loss[i], poles[i], slope[i], offset, c, exp, delay

            # Coarse search for latency, then refine jointly with the static curve.
            best = min(trial(d, 0, 0) for d in range(history + 1))
            candidates = [
                trial(d, c, e)
                for d in range(max(0, best[-1] - 1), min(history, best[-1] + 1) + 1)
                for c in ((0,) if linear else (0, 0.01, 0.03, 0.06))
                for e in ((0, 1) if use_voltage else (0,))
            ]
            best = min(candidates)
            if not np.isfinite(best[0]):
                raise ValueError("unidentifiable drive")
            result.append(best[1:])
        arrays = np.array(result).T
        return cls(*arrays[:-1], arrays[-1].astype(int))

    def predict(self, b, v, starts, length):
        state = b[10:14, :, starts].reshape(4, -1) / 1000
        for t in range(length):
            u = np.array(
                [b[6 + j][:, starts + t - d].ravel() for j, d in enumerate(self.delay)]
            )
            volts = np.array([v[:, starts + t - d].ravel() for d in self.delay])
            state += (1 - self.pole[:, None]) * (self.equilibrium(u, volts) - state)
        return state


def moment(signs, rpm, v, power, exponent):
    # Positive rotor speeds, signed projection onto the observed quad geometry.
    return (
        (signs @ (rpm**power).reshape(4, -1)).reshape(3, *rpm.shape[1:])
        * v**exponent
        / 4
    )


def centered(x):
    return (x - x.mean(-1, keepdims=True)).reshape(3, -1)


def signals(torque, gyro, rate, delays, stride=1):
    h = round(0.01 * rate)
    # Align to identical gyro increments for all models, including the V21 control.
    k = np.arange(round(0.008 * rate), gyro.shape[-1] - h, stride)
    y = centered((gyro[:, :, k + h] - gyro[:, :, k]) * rate / h)
    summed = np.cumsum(torque, axis=2)

    def delayed(x):
        return np.stack(
            [a[:, k + h - d] - a[:, k - d] for a, d in zip(x, delays, strict=True)]
        )

    return centered(delayed(summed) / h), centered(delayed(torque) * rate / h), y


def regress(a, d, y, yaw):
    aa = a @ a
    if aa <= 1e-15:
        return np.inf, 0, 0
    gain = a @ y / aa
    lead = 0
    if yaw:
        ad = a @ d
        dd = d @ d
        det = aa * dd - ad * ad
        if det > 1e-10 * aa * dd:
            g = (dd * (a @ y) - ad * (d @ y)) / det
            l = (aa * (d @ y) - ad * (a @ y)) / det
            if g > 0 and l > 0:
                gain, lead = g, l
    if gain <= 0:
        return np.inf, 0, 0
    return np.mean((y - a * gain - d * lead) ** 2), gain, lead


@dataclass
class Physical:
    signs: np.ndarray
    motors: Drive
    reference: float | None
    gains: np.ndarray
    delays: np.ndarray
    powers: np.ndarray
    exponents: np.ndarray

    @classmethod
    def fit(cls, b, rate, *, delay_only=False):
        signs = mixer(b)
        ref = float(np.median(b[36])) if len(b) > 36 and not delay_only else None
        v = voltage(b, ref)
        drive = Drive.fit(b, v, rate, ref is not None, linear=delay_only)
        best = [(np.inf,)] * 3
        for power in (2.0,) if delay_only else (2.0, 1.5, 2.5):
            for exponent in (0, -1, 1) if ref else (0,):
                torque = moment(signs, b[10:14] / 1000, v, power, exponent)
                for lag in range(1, round(0.008 * rate) + 1):
                    data = signals(torque, b[21:24], rate, [lag] * 3, 5)
                    for j, (a, d, y) in enumerate(zip(*data, strict=True)):
                        trial = (*regress(a, d, y, j == 2), lag, power, exponent)
                        best[j] = min(best[j], trial)
        if not all(np.isfinite(row[0]) for row in best):
            raise ValueError("unidentifiable torque")
        params = np.array(best).T
        return cls(signs, drive, ref, params[1:3], params[3].astype(int), *params[4:])

    def plant(self, b, count, rate):
        return Plant(self, b, count, rate)


class Plant:
    def __init__(self, body, b, count, rate):
        self.rate = rate
        self.body = body
        self.v = voltage(b, body.reference)
        self.rpm = b[10:14] / 1000
        self.count = count
        n = count * b.shape[1]
        self.drpm = np.zeros((4, n))
        self.prev = np.zeros((3, n))
        self.commands = np.zeros((1 + max(body.motors.delay), 4, n))
        self.acc = np.zeros((1 + max(body.delays), 3, n))

    def advance(self, k, new, old):
        m = self.body
        drive = m.motors
        v = np.tile(self.v[:, k], self.count)
        ring = self.commands
        ring[k % len(ring)] = drive.equilibrium(new, v) - drive.equilibrium(old, v)
        delayed = ring[(k - drive.delay) % len(ring), np.arange(4)]
        self.drpm += (1 - drive.pole[:, None]) * (delayed - self.drpm)
        t = min(k + 1, self.rpm.shape[-1] - 1)
        rpm = np.tile(self.rpm[:, :, t], self.count)
        speed = np.maximum(0, rpm + self.drpm)
        return rpm, speed, t

    def step(self, k, new, old, gyro_delta=None):
        m = self.body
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
        gain, lead = m.gains[:, :, None]
        self.acc[k % len(self.acc)] = (
            gain * torque + lead * (torque - self.prev) * self.rate
        )
        self.prev = torque
        return self.acc[(k - m.delays) % len(self.acc), np.arange(3)]
