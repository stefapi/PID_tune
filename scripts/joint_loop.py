"""V28. Joint closed-loop frequency fit with colored output disturbances."""

from dataclasses import dataclass

import numpy as np
from instrumental import controller, identify, reclose, transfer
from observer import project


def signals(b, rate, hz, signs):
    n = b.shape[-1]
    bins = np.rint(hz * n / rate).astype(int)
    if not np.allclose(bins * rate / n, hz, rtol=0.0002):
        raise ValueError("incompatible frequency grid")

    def fft(x):
        return np.fft.rfft((x - x.mean(-1, keepdims=True)) * np.hanning(n))[..., bins]

    return fft(b[14:17]), fft(b[21:24]), fft(project(signs, b[6:10])), fft(b[33:36])


def regress(r, y):
    return (r.conj() * y).sum(1) / np.maximum((abs(r) ** 2).sum(1), 1e-12)


@dataclass
class Loop:
    g: np.ndarray
    pid: np.ndarray
    ff: np.ndarray

    def predict(self, ratio):
        # The pilot feedforward contributes to ordinary flight only.
        p, i, d = self.pid * ratio.T[:, :, None]
        k = (p + i + d).T
        rhs = (p + i + self.ff).T
        u = np.linalg.solve(
            np.eye(3) + k[:, :, None] * self.g, np.eye(3) * rhs[:, :, None]
        )
        return self.g @ u, u

    def chirp(self, ratio):
        return reclose(self.g, self.pid, ratio)


def whiten(residual):
    """Smoothed closed-loop disturbance PSD, floored to bound precision."""
    power = (abs(residual) ** 2).mean(-2)
    smooth = np.lib.stride_tricks.sliding_window_view(
        np.pad(power, ((0, 0), (2, 2)), mode="edge"), 5, axis=-1
    ).mean(-1)
    return 1 / np.maximum(smooth + 0.05 * smooth.mean(-1, keepdims=True), 1e-12)


def calibrate(base, r, y, u, hz, colored, delay_ms):
    # Per-axis log multipliers for plant, P, I, D and FF plus delay in ms.
    g = np.diagonal(base.g, axis1=1, axis2=2).T
    obs = np.stack((y, u))
    target = np.stack((regress(r, y), regress(r, u)))
    power = (abs(r) ** 2).sum(1)
    theta = np.zeros((3, 6))

    def responses(x):
        a, p, i, d, f, t = np.moveaxis(x, -1, 0)[..., None]
        plant = g * np.exp(a - 2j * np.pi * hz * t / 1000)
        pi = base.pid[0] * np.exp(p) + base.pid[1] * np.exp(i)
        motor = (pi + base.ff * np.exp(f)) / (
            1 + plant * (pi + base.pid[2] * np.exp(d))
        )
        return plant, motor, np.stack((plant * motor, motor), axis=-3)

    scale = np.array([0.6, 0.2, 0.3, 0.3, 0.3, 1.0])
    precision = np.ones_like(target.real)
    for step in range(3):
        if step and colored:
            residual = obs - responses(theta)[2][:, :, None] * r
            precision = np.stack([whiten(v) for v in residual])
        w = precision * power
        w /= np.maximum(
            (precision * (abs(obs) ** 2).sum(2)).sum(-1, keepdims=True), 1e-12
        )
        # Coordinate search evaluates all axes independently. Include the
        # current solution to ensure each fixed-weight pass is non-increasing.
        for width in (2, 1, 0.5, 0.25):
            for j in range(6):
                trial = np.broadcast_to(theta, (9, *theta.shape)).copy()
                trial[:, :, j] = np.clip(
                    theta[:, j] + np.linspace(-width, width, 9)[:, None] * scale[j],
                    -2 * scale[j],
                    2 * scale[j],
                )
                if j == 5:
                    trial[:, :, j] = np.maximum(trial[:, :, j], -delay_ms)
                err = responses(trial)[2] - target
                cost = (w * abs(err) ** 2).sum((1, 3)) + 0.01 * (
                    trial[:, :, j] / scale[j]
                ) ** 2
                theta[:, j] = trial[cost.argmin(0), np.arange(3), j]
    plant = responses(theta)[0]
    return Loop(
        plant.T[:, :, None] * np.eye(3),
        base.pid * np.exp(theta[:, 1:4].T[:, :, None]),
        base.ff * np.exp(theta[:, 4, None]),
    ), theta


def fit(f, b):
    hz = np.fft.rfftfreq(b.shape[-1], 1 / f.rate)
    hz = hz[(hz >= 5) & (hz <= 60)]
    models = identify(b, f.rate)
    signs = models["direct"].plant.signs
    r, y, u, ff = signals(b, f.rate, hz, signs)
    pid = controller(f, b, hz, signs)
    effort = b[17:20] - b[17:20].mean(-1, keepdims=True)
    scale = (project(signs, b[6:10]) * effort).sum((1, 2)) / (effort**2).sum((1, 2))
    feed = regress(r, ff) * scale[:, None]
    integ = 1 / (f.rate * np.expm1(2j * np.pi * hz / f.rate))
    loops = {
        k: Loop(transfer(models[k].plant, hz) * integ[:, None, None], pid, feed)
        for k in ("direct", "mimo")
    }
    params = {}
    for k in ("joint", "colored"):
        loops[k], params[k] = calibrate(
            loops["direct"],
            r,
            y,
            u,
            hz,
            k == "colored",
            1000 * models["direct"].plant.delay / f.rate,
        )
    return hz, signs, loops, params


def evaluate(loops, ratio, data):
    r, y, u, _ = data

    def error(h, v):
        residual = v - (h @ r.transpose(2, 0, 1)).transpose(1, 2, 0)
        return (
            100
            * np.linalg.norm(residual, axis=(1, 2))
            / np.maximum(np.linalg.norm(v, axis=(1, 2)), 1e-12)
        )

    return {
        k: np.stack(
            [error(h, v) for h, v in zip(m.predict(ratio), (y, u), strict=True)]
        )
        for k, m in loops.items()
    }


def choose(scores):
    return min(scores, key=lambda k: scores[k].mean())
