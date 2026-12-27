"""Experimental single-axis Blackbox model. No dependency on reserved sweeps."""

from dataclasses import dataclass

import numpy as np

from pid_tune.analysis import chirp
from pid_tune.analysis.chain import PT_CORRECTION, chain
from pid_tune.analysis.response import welch

FIELDS = ("setpoint", "gyroADC", "axisP", "axisI", "axisD", "axisF")


@dataclass(frozen=True)
class Model:
    rate: float
    mix: float
    rotor: float
    tau: float
    acceleration: float
    delay: int
    pid: tuple[float, float, float]
    alphas: tuple[float, ...]
    lead: float
    signs: tuple[float, ...]
    mixer_fit: float
    rotor_fit: float
    body_fit: float
    damping: float = 0.0

    def transfer(self, hz, scale=(1, 1, 1)):
        q = np.exp(-2j * np.pi * hz / self.rate)
        derivative = self.rate * (1 - q)
        pole = np.exp(-1 / (self.rate * self.tau))
        g = (
            (1 + self.lead * derivative)
            * self.mix
            * self.rotor
            * self.acceleration
            * q**self.delay
            * (1 - pole)
            / (1 - pole * q)
            / (derivative + self.damping)
        )
        p, i, d = np.multiply(self.pid, scale)
        c = p + i / derivative
        b = (
            d
            * derivative
            * np.prod([a / (1 - (1 - a) * q) for a in self.alphas], axis=0)
        )
        return g, g * c / (1 + g * (c + b))

    def radius(self, scale=(1, 1, 1)):
        """Roots in z of the discrete characteristic equation written in q=1/z."""
        from numpy.polynomial import Polynomial

        q = Polynomial([0.0, 1.0])
        derivative = (1 - q) * self.rate
        pole = float(np.exp(-1 / (self.rate * self.tau)))
        den = Polynomial([1.0])
        for a in self.alphas:
            den *= 1 - (1 - a) * q
        p, i, d = map(float, np.multiply(self.pid, scale))
        feedback = (p * derivative + i) * den + derivative**2 * (
            d * float(np.prod(self.alphas))
        )
        gain = float(self.mix * self.rotor * self.acceleration * (1 - pole))
        char = (1 - pole * q) * derivative * (
            derivative + self.damping
        ) * den + q**self.delay * (1 + derivative * float(self.lead)) * gain * feedback
        return float(np.max(abs(np.roots(char.coef))))


def windows(data, j, *, extra=(), contacts=False):
    """Clock-checked, disjoint Acro windows with all motor channels."""
    s = data.session
    vals = data.values
    names = [f"{k}[{j}]" for k in FIELDS] + [
        f"{k}[{i}]" for k in ("motorPercent", "eRPM") for i in range(4)
    ]
    names.extend(extra)
    if not all(name in vals for name in names):
        raise ValueError("channels")
    raw = np.stack([vals[name] for name in names]).astype(float)
    eligible = (
        np.isfinite(raw).all(0)
        & ((vals["motorMargin"] >= 0) if contacts else (vals["motorMargin"] > 0))
        & (raw[10:14] > 0).all(0)
    )
    pairs = np.zeros(len(eligible) - 1, bool)
    for a, b in s["free_flight_ranges"]:
        if b > a + 1:
            pairs[a : b - 1] = True
    for q in chirp.candidates(s):
        if pairs[q["start"] : q["end"] - 1].any():
            raise ValueError("overlap")
    pairs &= eligible[:-1] & eligible[1:]
    rate = s["measured_hz"]
    sp = welch(data.time.astype(np.int64), raw[0], raw[1], pairs, rate)
    starts = sp.starts[::2]
    grid = starts[:, None] + np.arange(sp.size)
    blocks = raw[:, grid]
    # Keep whole windows together; the same two-second interval has one role.
    groups = starts // round(2 * rate)
    inside = groups == (starts + sp.size - 1) // round(2 * rate)
    return blocks[:, inside], groups[inside]


def scalar_fit(x, y):
    # Positive real gain and fraction of the output energy explained.
    energy = (abs(x) ** 2).sum()
    if not energy or not np.any(y):
        raise ValueError("no excitation")
    gain = (x.conj() * y).real.sum() / energy
    quality = 1 - (abs(y - gain * x) ** 2).sum() / (abs(y) ** 2).sum()
    return float(gain), float(quality)


def identify(blocks, session, axis, *, instrumental=False, endpoint=None):
    if blocks.shape[1] < 4:
        raise ValueError("few windows")
    rate = session["measured_hz"]
    n = blocks.shape[-1]
    u = blocks[2:6].sum(0)
    motors = blocks[6:10]
    # Infer a balanced ±1 direction rather than assuming motor order.
    contrast = motors - motors.mean(0)
    signs = np.sign(((u - u.mean(1, keepdims=True)) * contrast).sum((1, 2)))
    if not np.all(abs(signs) == 1) or signs.sum() != 0:
        raise ValueError("ambiguous mixer")
    m = (contrast * signs[:, None, None]).mean(0)
    squared = (blocks[10:] / 1000) ** 2
    rpm = (squared * signs[:, None, None]).mean(0)
    hz = np.fft.rfftfreq(n, 1 / rate)
    keep = (hz >= 5) & (hz <= 45)
    hz = hz[keep]
    q = np.exp(-2j * np.pi * hz / rate)
    derivative = rate * (1 - q)

    def spectrum(x):
        return np.fft.rfft((x - x.mean(1, keepdims=True)) * np.hanning(n))[:, keep]

    motor = spectrum(m)
    speed = spectrum(rpm)
    mix, mq = scalar_fit(spectrum(u), motor)

    def rotor(tau):
        pole = np.exp(-1 / (rate * tau))
        gain, fit = scalar_fit(motor * (1 - pole) / (1 - pole * q), speed)
        return fit, gain, tau

    rq, rg, tau = max(rotor(ms / 1000) for ms in range(1, 81))
    # Differentiate before windowing to suppress leakage from constant rates.
    r, y, p, i, d, _ = blocks[:6]

    def delta(x):
        return rate * np.diff(x, axis=1, prepend=x[:, :1])

    acceleration = spectrum(delta(y))
    raw_acceleration = acceleration
    instrument = spectrum(r)

    def moment(v):
        return (instrument.conj() * v).sum(0) / np.maximum(
            np.linalg.norm(instrument, axis=0), 1e-12
        )

    if instrumental:
        speed = moment(speed)
        acceleration = moment(acceleration)

    def body(lag):
        # A rate change of the rotors can contribute to reaction torque.
        x = speed * q**lag
        bg, fit = scalar_fit(x, acceleration)
        if axis != "yaw":
            return fit, bg, lag, 0.0
        dx = x * derivative
        matrix = np.column_stack([x.ravel(), dx.ravel()])
        lhs = matrix.conj().T
        a, b = np.linalg.lstsq(
            (lhs @ matrix).real, (lhs @ acceleration.ravel()).real, rcond=None
        )[0]
        if a > 0 and b >= 0:
            residual = acceleration - a * x - b * dx
            return (
                1 - (abs(residual) ** 2).sum() / (abs(acceleration) ** 2).sum(),
                a,
                lag,
                b / a,
            )
        return fit, bg, lag, 0.0

    bq, bg, lag, lead = max(body(k) for k in range(1, 1 + round(0.006 * rate)))
    filters = [
        v
        for v in chain(session).stages
        if v.key.startswith("dterm_lpf") and v.enabled is not False
    ]
    alphas = []
    for stage in filters:
        cutoff = stage.cutoff
        if not stage.modeled:
            dyn = session["parameters"].get("dterm_lpf1_dyn_hz", {}).get("value")
            if (
                stage.key != "dterm_lpf1"
                or not dyn
                or not dyn["min"]
                or stage.kind not in PT_CORRECTION
            ):
                raise ValueError("D filter")
            cutoff = dyn[endpoint] if endpoint else (dyn["min"] + dyn["max"]) / 2
        k = 2 * np.pi * cutoff * PT_CORRECTION[stage.kind] / rate
        alphas.extend([float(k / (1 + k))] * int(stage.kind[-1]))
    if not alphas:
        raise ValueError("D filter")
    error = spectrum(r - y)
    kp, _ = scalar_fit(error, spectrum(p))
    ki, _ = scalar_fit(error, spectrum(delta(i)))
    kd, _ = scalar_fit(
        -raw_acceleration * np.prod([a / (1 - (1 - a) * q) for a in alphas], axis=0),
        spectrum(d),
    )
    if min(mix, rg, bg, kp, ki, kd) <= 0:
        raise ValueError("nonpositive fit")
    return Model(
        rate,
        mix,
        rg,
        tau,
        bg,
        lag,
        (kp, ki, kd),
        tuple(alphas),
        lead,
        tuple(signs),
        mq,
        rq,
        bq,
    )


def replay(model, blocks, scales, *, disturbance=None, allocator=None, integral=None):
    """Simulate all windows and candidates in parallel, holding other axes fixed."""
    p, i, d = np.array(model.pid)[:, None, None] * np.asarray(scales).T[:, :, None]
    r, y, _, initial, _, ff = blocks[:6]
    if allocator is None:
        signs = np.array(model.signs)[:, None, None]
        residual = blocks[6:10] - model.mix * signs * blocks[2:6].sum(0)
        # Simultaneous min/max allowed by all four motors with this mix.
        lo = np.where(signs > 0, -residual, residual - 100).max(0) / model.mix
        hi = np.where(signs > 0, 100 - residual, residual).min(0) / model.mix
        if np.any(lo > hi):
            raise ValueError("inconsistent mixer")
    pole = np.exp(-1 / (model.rate * model.tau))
    size = (len(scales), len(r))
    integrator = np.broadcast_to(initial[:, 0], size).copy()
    speed = np.broadcast_to(y[:, 0], size).copy()
    rotor = np.zeros(size)
    history = np.zeros((model.delay, *size))
    states = np.zeros((len(model.alphas), *size))
    out = np.empty((*size, r.shape[-1]))
    clipped = np.zeros_like(out, dtype=bool)
    effort = np.zeros_like(out)
    for k in range(r.shape[-1]):
        slot = k % model.delay
        acc = (history[slot] - model.damping * speed) / (1 + model.damping / model.rate)
        if disturbance is not None:
            acc += disturbance[:, k] / (1 + model.damping / model.rate)
        speed += acc / model.rate
        out[:, :, k] = speed
        filtered = acc
        for a, state in zip(model.alphas, states, strict=True):
            state += a * (filtered - state)
            filtered = state
        e = r[:, k] - speed
        change_i = i * e / model.rate
        if integral is None:
            integrator += change_i
        else:
            integrator = integral(k, integrator, change_i)
        effort[:, :, k] = d * filtered
        requested = p * e + integrator - d * filtered + ff[:, k]
        if allocator is None:
            applied = np.clip(requested, lo[:, k], hi[:, k])
        else:
            applied = allocator(k, requested)
        clipped[:, :, k] = requested != applied
        change = (1 - pole) * (model.rotor * model.mix * applied - rotor)
        rotor += change
        history[slot] = model.acceleration * (rotor + model.lead * model.rate * change)
    return out, clipped, effort
