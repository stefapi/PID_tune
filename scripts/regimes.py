"""V29. Source-conditioned Betaflight schedules and local closed-loop models."""

from dataclasses import dataclass

import numpy as np
from joint_loop import fit
from motor_reserve import allocate
from quad import d_boost, filtered_acceleration, schedules


def features(f, b):
    throttle = b[20].mean(-1)
    rpm = b[10:14].mean((0, 2)) * 100 / f.ctrl.pairs
    activity = np.sqrt(np.mean(np.diff(b[14:17], axis=-1) ** 2, axis=(0, 2))) * f.rate
    return np.column_stack((throttle, rpm, np.log1p(activity)))


def partition(train, test):
    """Three balanced load levels, fitted on source descriptors only."""
    center = train.mean(0)
    scale = np.maximum(train.std(0), 1e-8)
    x = (train - center) / scale
    z = (test - center) / scale
    cuts = np.quantile(x.mean(1), [1 / 3, 2 / 3])
    return np.searchsorted(cuts, x.mean(1)), np.searchsorted(cuts, z.mean(1))


def authority(pid, limits, signs):
    clipped = np.clip(pid, -limits, limits)
    diff = 0.1 * np.einsum("am,awt->mwt", signs, clipped)
    scale, _ = allocate(diff.min(0), diff.max(0), 50)
    # Incremental slope of the hard stop with mixer compression.
    return ((abs(pid) < limits) * scale).mean(-1)


def gains(f, b, signs, pid):
    p, _, tpa = schedules(f.h, b, f.rate)
    d0 = f.pid[:, 2, None, None]
    d = pid[:, 2, None, None]
    ceiling = np.array(f.h["d_max"].split(","), float)[:, None, None]
    boost = 0
    if np.any(ceiling > d0) or np.any(ceiling > d):
        boost = d_boost(
            f.h, filtered_acceleration(f.h, b[21:24], f.rate), b[33:36], f.rate
        )
    original = d0 + np.maximum(0, ceiling - d0) * boost
    effective = d + np.maximum(0, ceiling - d) * boost
    ratio = np.divide(pid, f.pid, out=np.ones_like(pid, float), where=f.pid != 0)
    if np.any((f.pid == 0) & (pid != 0)):
        raise ValueError("cannot scale inactive PID term")
    relative = np.divide(
        effective, original, out=np.ones_like(effective, float), where=original != 0
    )
    effort = (
        b[30:33] * ratio[:, 0, None, None]
        + b[24:27] * ratio[:, 1, None, None]
        + b[27:30] * relative
        + b[33:36]
    )
    slope = authority(effort, np.asarray(f.ctrl.limits)[:, None, None], signs)
    # Logged PID traces already contain source scheduling. Normalize these
    # multipliers against the source mean when applying them to a fitted loop.
    derivative = np.divide(
        effective, d0, out=np.ones_like(effective, float), where=d0 != 0
    )
    terms = np.stack(
        (
            p.mean(-1) * ratio[:, 0, None],
            np.broadcast_to(ratio[:, 1, None], slope.shape),
            (derivative * tpa).mean(-1),
        )
    )
    return terms * slope, slope


def response(loop, factors, pilot):
    """Diagonal joint fit, one frozen operating point per window."""
    plant = loop.g.diagonal(axis1=1, axis2=2).T[:, None, :]
    p, i, d = loop.pid[:, :, None, :] * factors[..., None]
    u = (p + i + (loop.ff[:, None, :] if pilot else 0)) / (1 + plant * (p + i + d))
    return plant * u, u


@dataclass
class Bank:
    hz: np.ndarray
    signs: np.ndarray
    x: np.ndarray
    loops: list
    labels: np.ndarray
    factors: np.ndarray
    mimo: list | None = None

    def predict(self, x, factors=None, pilot=True, pid_ratio=None):
        _, labels = partition(self.x, x)
        if factors is None:
            # Infer schedules without reading the test gyro, PID or commands.
            delta = (x[:, None] - self.x) / np.maximum(self.x.std(0), 1e-8)
            near = np.argsort((delta**2).sum(-1), axis=1)[:, :8]
            factors = self.factors[:, :, near].mean(-1)
        result = {}
        for name, local, scheduled in (
            ("joint", False, False),
            ("scheduled", False, True),
            ("local", True, False),
            ("combined", True, True),
        ):
            curves = np.empty((2, 3, len(x), len(self.hz)), complex)
            for k, loop in enumerate(self.loops):
                if local != (k > 0):
                    continue
                train = self.labels == k - 1 if local else np.ones(len(self.x), bool)
                test = labels == k - 1 if local else np.ones(len(x), bool)
                if not test.any():
                    continue
                if scheduled:
                    base = self.factors[:, :, train].mean(-1, keepdims=True)
                    if np.any(base <= 0):
                        raise ValueError("no control authority")
                    ratio = factors[:, :, test] / base
                else:
                    ratio = (np.ones((3, 3)) if pid_ratio is None else pid_ratio.T)[
                        :, :, None
                    ]
                curves[:, :, test] = np.stack(response(loop, ratio, pilot))
            result[name] = curves
        return result

    def injection(self, ratio, factors):
        predicted = self.predict(self.x, factors, pilot=False, pid_ratio=ratio)
        return {k: v[0].mean(1).T[:, :, None] * np.eye(3) for k, v in predicted.items()}


def train(f, b):
    hz, signs, loops, _ = fit(f, b)
    x = features(f, b)
    labels, _ = partition(x, x)
    models = [loops["joint"]]
    mimo = []
    for j in range(3):
        mask = labels == j
        if mask.sum() < 12:
            models.append(loops["joint"])
            mimo.append(loops["mimo"])
            continue
        _, local_signs, local, _ = fit(f, b[:, mask])
        if not np.array_equal(signs, local_signs):
            raise ValueError("inconsistent mixer")
        models.append(local["joint"])
        mimo.append(local["mimo"])
    return Bank(hz, signs, x, models, labels, gains(f, b, signs, f.pid)[0], mimo)
