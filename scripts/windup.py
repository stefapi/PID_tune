"""V20. Conditional dynamic idle, I-term relax and paired tracking cost."""

from dataclasses import dataclass

import numpy as np
from motor_reserve import Config, inverse_thrust

from pid_tune.blackbox.headers import sessions


@dataclass(frozen=True)
class Controller:
    config: Config
    limits: tuple
    dt: float
    pairs: int
    idle_hz: float
    gains: tuple
    maximum: float
    i_limit: float
    cutoff: float

    @classmethod
    def read(cls, path, axis):
        h = next(sessions(path)).headers
        config = Config.read(path, axis)
        if h["iterm_relax"] != "1" or h["iterm_relax_type"] != "1":
            raise ValueError("expected RP setpoint relax")
        if int(h["abs_control_gain"]) or int(h["use_integrated_yaw"]):
            raise ValueError("unsupported integral mode")
        limit = float(h["pidsum_limit"])
        return cls(
            config,
            (limit, limit, float(h["pidsum_limit_yaw"])),
            1e-6 * int(h["looptime"]) * int(h["pid_process_denom"]),
            int(h["motor_poles"]) // 2,
            float(h["dyn_idle_min_rpm"]) * 100 / 60,
            tuple(float(h[f"dyn_idle_{k}_gain"]) for k in "pid"),
            float(h["dyn_idle_max_increase"]) * 0.001,
            config.limit * float(h["iterm_windup"]) / 100,
            0 if axis == "yaw" else float(h["iterm_relax_cutoff"]),
        )

    def histories(self, b, rate):
        steps = round(1 / (rate * self.dt))
        if steps < 1 or abs(steps * rate * self.dt - 1) > 0.02:
            raise ValueError("unsupported logging rate")
        hz = b[10:14].min(0) * (100 / (60 * self.pairs))
        idle = np.zeros_like(hz, dtype=float)
        relax = np.ones_like(idle)
        p, i, d = self.gains
        smooth = hz[:, 0].copy()
        acc = np.zeros(len(smooth))
        low = b[0, :, 0].copy()
        alpha = 1 / (1 + 1 / (2 * np.pi * self.cutoff * self.dt)) if self.cutoff else 0
        for k, current in enumerate(hz.T):
            error = self.idle_hz - current
            for _ in range(steps):
                delta = 40 * self.dt * (current - smooth)
                smooth += delta
                acc = np.clip(
                    acc + np.maximum(-0.1, error) * i * 0.01 * self.dt, 0, self.maximum
                )
                if alpha:
                    low += alpha * (b[0, :, k] - low)
                    relax[:, k] -= np.minimum(1, abs(b[0, :, k] - low) / 40) / steps
            if self.idle_hz:
                idle[:, k] = np.clip(
                    error * p * 0.00015 + acc - delta * d * 0.0000003 / self.dt,
                    0,
                    self.maximum,
                )
        return idle, relax


class Replay:
    """Hold measured RPM and the other axes fixed for each paired scenario."""

    def __init__(self, ctrl, b, rate, signs):
        self.ctrl = ctrl
        self.estimated, self.relax = ctrl.histories(b, rate)
        # A recorded post-mixer motor output cannot lie below its common floor.
        self.idle = np.minimum(self.estimated, b[6:10].min(0) / 100)
        t = ctrl.config.thrust
        normalized = np.clip((b[6:10] - 100 * self.idle) / (1 - self.idle), 0, 100)
        collective = inverse_thrust(normalized, t).mean(0)
        limits = np.array(ctrl.limits)[:, None, None]
        self.raw = collective + 0.1 * np.einsum(
            "am,awt->mwt", signs, np.clip(b[17:20], -limits, limits)
        )

    def expand(self, n):
        if n % self.idle.shape[0]:
            raise ValueError("incomplete scenario")
        count = n // self.idle.shape[0]
        self.range = np.tile(1 - self.idle, (count, 1))
        self.factor = np.tile(self.relax, (count, 1))
        self.output = np.tile(self.raw, (1, count, 1))

    def integrate(self, k, state, change):
        limit = self.ctrl.i_limit
        return np.clip(state + self.factor[:, k] * change, -limit, limit)

    def drive(self, k, applied):
        return applied * self.range[:, k]


def choose(checks, w, cost):
    valid = np.logical_and.reduce([e.qualifies(w) for e in checks])
    floor = np.minimum.reduce([e.floor(w) for e in checks]) - cost
    valid &= floor >= 0.1
    valid[0] = False
    return int(np.argmax(np.where(valid, floor, -np.inf))) if valid.any() else 0
