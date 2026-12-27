"""V33. Recorded LPF2 responses, split spectral support and frozen noise replay."""

from dataclasses import dataclass, replace
from itertools import product

import numpy as np
from instrumental import controller
from joint_loop import regress, signals
from lpv import ratios

from pid_tune.analysis.chain import Stage, chain


@dataclass(frozen=True)
class Filters:
    gyro: Stage
    d: Stage

    @classmethod
    def read(cls, session):
        stages = {s.key: s for s in chain(session).stages}
        pair = cls(stages["gyro_lpf2"], stages["dterm_lpf2"])
        if not pair.gyro.modeled or not pair.d.modeled:
            raise ValueError("unmodeled LPF2")
        return pair

    @property
    def cutoffs(self):
        return self.gyro.cutoff, self.d.cutoff

    def grid(self):
        for a, b in product((0.9, 1, 1.1), repeat=2):
            yield Filters(
                replace(self.gyro, cutoff=round(self.gyro.cutoff * a)),
                replace(self.d, cutoff=round(self.d.cutoff * b)),
            )

    def relative(self, new, hz):
        return new.gyro.transfer(hz) / self.gyro.transfer(hz), new.d.transfer(
            hz
        ) / self.d.transfer(hz)


def adjusted(bank, current, new):
    gyro, d = current.relative(new, bank.hz)
    loops = []
    for loop in bank.loops:
        pid = loop.pid.copy()
        pid[2] *= d
        loops.append(replace(loop, g=loop.g * gyro[:, None, None], pid=pid))
    return replace(bank, loops=loops)


def coherence(x, y):
    return (
        abs(regress(x, y)) ** 2
        * (abs(x) ** 2).sum(1)
        / np.maximum((abs(y) ** 2).sum(1), 1e-12)
    )


def spectrum(f, b, signs):
    hz = np.fft.rfftfreq(b.shape[-1], 1 / f.rate)
    hz = hz[(hz >= 5) & (hz <= min(300, 0.4 * f.rate))]
    r, y, u, _ = signals(b, f.rate, hz, signs)
    return hz, regress(u, y), coherence(u, y), coherence(r, u), regress(r, u), r, u


def support(f, train, test, signs, filters):
    hz, h, c, strength, first, _, _ = spectrum(f, train, signs)
    _, other, valid, _, _, r, u = spectrum(f, test, signs)
    skill = 1 - (abs(u - first[:, None] * r) ** 2).sum(1) / np.maximum(
        (abs(u) ** 2).sum(1), 1e-12
    )
    db = 20 * np.log10(np.maximum(abs(h), 1e-12) / np.maximum(abs(other), 1e-12))
    phase = np.angle(h * other.conj(), deg=True)
    repeat = (np.minimum(c, valid) >= 0.5) & (abs(db) <= 3) & (abs(phase) <= 30)
    trusted = repeat & (strength >= 0.2) & (skill >= 0.1)
    return hz, h, c, skill, repeat, trusted, h / filters.gyro.transfer(hz)


class Noise:
    """Replay changes to high-frequency motor commands with fixed gyro and sticks."""

    def __init__(self, f, b, signs):
        hz = np.fft.rfftfreq(b.shape[-1], 1 / f.rate)
        self.hz = hz[(hz > 60) & (hz <= min(300, 0.4 * f.rate))]
        r, y, u, _ = signals(b, f.rate, self.hz, signs)
        self.coeff = controller(f, b, self.hz, signs)
        self.pid = f.pid
        x = np.stack((u, r, y), axis=-1).transpose(0, 2, 1, 3)
        self.gram = x.conj().swapaxes(-1, -2) @ x
        self.power = self.gram[:, :, 0, 0].real.sum(1)
        if np.any(self.power <= 0):
            raise ValueError("missing differential command")

    def change(self, target, current, new):
        gyro, d = current.relative(new, self.hz)
        p0, i0, d0 = self.coeff
        p, i, der = self.coeff * ratios(self.pid, target).T[:, :, None]
        delta = np.stack(
            (np.ones_like(p), p + i - p0 - i0, p0 + i0 + d0 - gyro * (p + i + der * d)),
            axis=-1,
        )
        power = np.einsum("afi,afij,afj->a", delta.conj(), self.gram, delta).real
        return 100 * (np.sqrt(power / self.power) - 1)


def dterm_check(f, b, hz, stage):
    """Compare the nominal derivative and LPF2 with the logged gyro-to-D path."""
    n = b.shape[-1]
    bins = np.rint(hz * n / f.rate).astype(int)

    def fft(x):
        return np.fft.rfft((x - x.mean(-1, keepdims=True)) * np.hanning(n))[..., bins]

    gyro, derivative = fft(b[21:24]), fft(b[27:30])
    measured = regress(gyro, derivative)
    nominal = (
        -0.000529
        * f.pid[:, 2, None]
        * stage.rate
        * (1 - np.exp(-2j * np.pi * hz / stage.rate))
        * stage.transfer(hz)
    )
    valid = (coherence(gyro, derivative) >= 0.8) & (abs(nominal) > 0)
    return np.divide(measured, nominal, out=np.zeros_like(measured), where=valid), valid
