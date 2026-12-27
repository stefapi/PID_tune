"""V21. Differential three-axis replay around the measured Blackbox trajectory."""

from dataclasses import dataclass

import numpy as np
from motor_reserve import allocate, thrust_curve
from study_coupled import mixer
from windup import Replay


@dataclass
class Motors:
    pole: np.ndarray
    slope: np.ndarray
    offset: np.ndarray

    def predict(self, u, initial):
        state = initial.T.copy()
        for x in u.T:
            state = self.pole * state + (1 - self.pole) * (self.slope * x + self.offset)
        return state.T


def chunks(b, horizon):
    # Every prediction starts at a measured RPM. Never bridge two windows.
    n = (b.shape[-1] - 1) // horizon
    u = b[6:10, :, : n * horizon].reshape(4, -1, horizon)
    rpm = b[10:14, :, : n * horizon + 1 : horizon] / 1000
    return u, rpm[:, :, :-1].reshape(4, -1), rpm[:, :, 1:].reshape(4, -1)


def fit_motors(b, rate, shared=False):
    u, start, end = chunks(b, round(rate * 0.02))
    if shared:
        u = u.reshape(1, -1, u.shape[-1])
        start, end = start.reshape(1, -1), end.reshape(1, -1)
    best = []
    for x, y, z in zip(u, start, end, strict=True):
        trials = []
        for ms in range(2, 161, 2):
            pole = np.exp(-1000 / (ms * rate))
            weights = (1 - pole) * pole ** np.arange(x.shape[-1] - 1, -1, -1)
            design = np.column_stack((x @ weights, np.full(len(x), weights.sum())))
            target = z - y * pole ** len(weights)
            weights_fit, _, rank, _ = np.linalg.lstsq(design, target, rcond=None)
            slope, offset = weights_fit
            if rank == 2 and slope > 0:
                trials.append(
                    (
                        np.mean((design @ [slope, offset] - target) ** 2),
                        pole,
                        slope,
                        offset,
                    )
                )
        if not trials:
            raise ValueError("unidentifiable motor")
        best.append(min(trials)[1:])
    return Motors(*np.array(best).T)


def rotor_signals(b, gyro, rate, signs):
    # Fit angular velocity increments over 10 ms from average rotor imbalance.
    torque = signs @ ((b[10:14] / 1000) ** 2).reshape(4, -1) / 4
    torque = torque.reshape(gyro.shape)
    h = round(rate * 0.01)
    lag = round(rate * 0.002)
    y = (gyro[:, :, h + lag :] - gyro[:, :, lag:-h]) * rate / h
    x = torque[:, :, :-lag]
    total = np.cumsum(x, axis=2)
    avg = (total[:, :, h:] - total[:, :, :-h]) / h
    derivative = (x[:, :, h:] - x[:, :, :-h]) * rate / h
    return tuple(
        (z - z.mean(-1, keepdims=True)).reshape(3, -1) for z in (avg, derivative, y)
    )


def rotor_map(b, gyro, rate, signs):
    gains = []
    for a, d, v in zip(*rotor_signals(b, gyro, rate, signs), strict=True):
        if not a.any():
            raise ValueError("unidentifiable body")
        j = len(gains)
        gain = a @ v / (a @ a)
        lead = 0
        if j == 2:
            g, l = np.linalg.lstsq(np.column_stack((a, d)), v, rcond=None)[0]
            if g > 0 and l > 0:
                gain, lead = g, l
        if not gain > 0:
            raise ValueError("unidentifiable body")
        gains.append((gain, lead))
    return np.array(gains).T


@dataclass
class Body:
    signs: np.ndarray
    motors: Motors
    gains: np.ndarray

    @classmethod
    def fit(cls, b, rate):
        signs = mixer(b)
        return cls(signs, fit_motors(b, rate), rotor_map(b, b[21:24], rate, signs))


def alpha(hz, rate):
    x = 2 * np.pi * hz / rate
    return x / (1 + x)


def pt2(x, hz, rate):
    a = alpha(hz * 1.553774, rate)
    out = np.empty_like(x)
    first = second = 0.0
    for k in range(x.shape[-1]):
        first = first + a * (x[..., k] - first)
        second = second + a * (first - second)
        out[..., k] = second
    return out


def schedules(h, b, rate):
    if int(h["tpa_mode"]) not in (0, 1) or int(h["tpa_low_always"]):
        raise ValueError("unsupported TPA")
    throttle = np.clip(b[20] / 100, 0, 1)
    point = (int(h["tpa_breakpoint"]) - 1000) / 1000
    tpa = 1 - int(h["tpa_rate"]) * 0.01 * np.maximum(0, throttle - point) / (1 - point)
    change = np.diff(throttle, axis=-1, prepend=throttle[:, :1]) * rate
    pulse = (
        abs(change)
        * (1 - throttle) ** 2
        * np.where(change > 0, 0.5 * (1 - throttle), 1)
    )
    boost = pt2(pulse, float(h["anti_gravity_cutoff_hz"]), rate) * int(
        h["anti_gravity_gain"]
    )
    rp = np.array([1.0, 1.0, 0.0])[:, None, None]
    ag = rp * boost
    p = 1 + 0.0034 * int(h["anti_gravity_p_gain"]) * 0.01 * ag / np.maximum(
        1, abs(b[14:17]) / 50
    )
    if int(h["tpa_mode"]) == 0:
        p *= tpa
    return p, 0.34 * ag, tpa


def filtered_acceleration(h, gyro, rate):
    acc = np.diff(gyro, axis=-1, prepend=gyro[..., :1]) * rate
    for hz, order in filters(h):
        a = alpha(hz * [0, 1, 1.553774, 1.961459][order], rate)
        for _ in range(order):
            for k in range(1, acc.shape[-1]):
                acc[..., k] = a * acc[..., k] + (1 - a) * acc[..., k - 1]
    return acc


class DMax:
    """Two PT2 filters and the feedforward branch, evaluated at the log rate."""

    def __init__(self, h, rate):
        self.gain = float(h["d_max_gain"])
        self.advance = float(h["d_max_advance"])
        if "9d3558c3f" in h["Firmware revision"]:
            self.advance *= self.gain / 100
        kf = np.array(h["ff_weight"].split(","), float)[:, None] * 0.00013754
        self.ff = np.divide(self.advance, kf, out=np.zeros_like(kf), where=kf > 0)
        self.a = alpha(85 * 1.553774, rate)
        self.b = alpha(35 * 1.553774, rate)
        self.x = self.y = self.u = self.v = 0.0

    def step(self, acc, f):
        self.x = self.x + self.a * (acc - self.x)
        self.y = self.y + self.a * (self.x - self.y)
        peak = np.maximum(abs(self.y) * self.gain, abs(f) * self.ff) * 0.00008 / 35
        self.u = self.u + self.b * (peak - self.u)
        self.v = self.v + self.b * (self.u - self.v)
        return np.minimum(1, self.v)


def d_boost(h, acc, ff, rate):
    state = DMax(h, rate)
    return np.stack(
        [state.step(acc[..., k], ff[..., k]) for k in range(acc.shape[-1])], axis=-1
    )


def mix(signs, pid, limits, collective, idle, thrust):
    clipped = np.clip(pid, -limits, limits)
    diff = 0.1 * (signs.T @ clipped)
    scale, shift = allocate(diff.min(0), diff.max(0), collective)
    command = thrust_curve(collective + shift + scale * diff, thrust)
    return 100 * idle + (1 - idle) * command, 1 - scale


def simulate(body, b, rate, h, ctrl, base, candidates):
    """Candidates [candidate,axis,PID]. Zero gain changes reproduce the recorded path."""
    count = len(candidates)
    n = b.shape[1]
    shape = (3, count * n)

    def expand(x):
        return np.repeat(x.T, n, axis=1)

    p, i, d = [expand(candidates[:, :, j]) for j in range(3)]
    p0, i0, d0 = base.T[:, :, None]
    ki = np.array([1, 1, 2.5])[:, None] * 0.244381
    limits = np.array(ctrl.limits)[:, None]
    ilim = limits * float(h["iterm_windup"]) / 100
    state = Replay(ctrl, b, rate, body.signs)
    collective = state.raw.mean(0)
    pf, ag, tpa = schedules(h, b, rate)
    sp = b[14:17]
    gyro = b[21:24]
    err = sp - gyro
    relax = np.broadcast_to(state.relax, err.shape).copy()
    relax[1] = ctrl.histories(np.concatenate((sp[1:2], b[1:14])), rate)[1]
    relax[2] = 1
    ceiling = np.array(h["d_max"].split(","), float)[:, None]
    dynamic = ceiling.any()
    if dynamic:
        acc = filtered_acceleration(h, gyro, rate)
        boost = d_boost(h, acc, b[33:36], rate)
        dmax = DMax(h, rate)
    stages = []
    for cutoff, order in filters(h):
        stages.extend(
            [
                (
                    alpha(cutoff * [0, 1, 1.553774, 1.961459][order], rate),
                    np.zeros(shape),
                )
                for _ in range(order)
            ]
        )
    plant = body.plant(b, count, rate) if hasattr(body, "plant") else None
    lag = round(0.002 * rate)
    if plant is not None:
        lag = 1
    history = np.zeros((lag, *shape))
    speed = np.zeros(shape)
    integ = np.zeros(shape)
    drpm = np.zeros((4, count * n))
    previous = np.zeros(shape)
    pole = body.motors.pole[:, None]
    slope = body.motors.slope[:, None]
    gain, lead = body.gains[:, :, None]
    tracking = np.zeros(shape)
    effort = np.zeros(shape)
    loss = np.zeros(count * n)
    tail = round(0.1 * rate)

    def tile(x):
        return np.tile(x, count)

    for k in range(b.shape[-1]):
        slot = k % lag
        acceleration = history[slot]
        speed += acceleration / rate
        for a, z in stages:
            z += a * (acceleration - z)
            acceleration = z
        error = tile(err[:, :, k])
        dp = 0.032029 * tile(pf[:, :, k]) * (p * (error - speed) - p0 * error)
        logged_i = tile(b[24:27, :, k])
        integ += (
            tile(relax[:, :, k])
            * (ki * (i - i0) * error - (ki * i + tile(ag[:, :, k])) * speed)
            / rate
        )
        integ = np.clip(logged_i + integ, -ilim, ilim) - logged_i
        kd, original = d, d0
        if dynamic:
            mult = dmax.step(tile(acc[:, :, k]) + acceleration, tile(b[33:36, :, k]))
            kd = d + np.maximum(0, ceiling - d) * mult
            original = d0 + np.maximum(0, ceiling - d0) * tile(boost[:, :, k])
        measured = tile(b[27:30, :, k])
        new_d = (
            measured * (kd / np.maximum(original, 1))
            - 0.000529 * kd * tile(tpa[:, k]) * acceleration
        )
        demand = tile(b[17:20, :, k])
        c, idle = collective[:, k], state.idle[:, k]
        old, _ = mix(body.signs, demand[:, :n], limits, c, idle, ctrl.config.thrust)
        new, short = mix(
            body.signs,
            demand + dp + integ + (new_d - measured),
            limits,
            tile(c),
            tile(idle),
            ctrl.config.thrust,
        )
        if plant is not None:
            history[slot] = plant.step(k, new, tile(old), speed)
        else:
            drpm = pole * drpm + (1 - pole) * slope * (new - tile(old))
            rpm = tile(b[10:14, :, min(k + 1, b.shape[-1] - 1)]) / 1000
            torque = body.signs @ (np.maximum(0, rpm + drpm) ** 2 - rpm**2) / 4
            history[slot] = gain * torque + lead * (torque - previous) * rate
            previous = torque
        if k >= tail:
            tracking += (error - speed) ** 2
            effort += new_d**2
            loss += short

    def rms(x):
        return np.sqrt(x.reshape(3, count, n).mean(2).T / (b.shape[-1] - tail))

    return (
        rms(tracking),
        rms(effort),
        100 * loss.reshape(count, n).mean(1) / (b.shape[-1] - tail),
    )


def filters(h):
    for j in (1, 2):
        hz = int(h[f"dterm_lpf{j}_static_hz"])
        if j == 1:
            lo, hi = map(int, h["dterm_lpf1_dyn_hz"].split(","))
            if lo:
                hz = (lo + hi) / 2
        if hz:
            yield hz, {0: 1, 2: 2, 3: 3}[int(h[f"dterm_lpf{j}_type"])]
