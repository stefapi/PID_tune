"""V26. Regularized instrumental frequency responses for three simultaneous inputs."""

from dataclasses import dataclass

import numpy as np
from observer import Plant, fit_axis, project, spectrum
from study_coupled import mixer

METHODS = ("direct", "iv", "mimo", "mimo_iv")


def transforms(u, y, r, rate):
    n = u.shape[-1] - 1
    hz = np.fft.rfftfreq(n, 1 / rate)
    keep = (hz >= 5) & (hz <= 80)

    def fft(x):
        data = np.fft.rfft((x - x.mean(-1, keepdims=True)) * np.hanning(n))
        return data[..., keep].transpose(2, 0, 1)

    return hz[keep], fft(u[..., :-1]), fft(np.diff(y, axis=-1) * rate), fft(r[..., :-1])


def adjoint(x):
    return x.conj().swapaxes(-1, -2)


def estimate(u, y, z, prior, *, joint, ridge=0.15):
    """Solve S_yz = G S_uz, shrinking weak directions toward diagonal H1.

    Inputs are complex spectra indexed by frequency, axis, window.
    """
    scale = np.linalg.norm(u, axis=2, keepdims=True)
    if np.any(scale < 1e-10):
        raise ValueError("unexcited motor direction")
    instruments = z / np.maximum(np.linalg.norm(z, axis=2, keepdims=True), 1e-12)
    a = (u / scale) @ adjoint(instruments)
    b = y @ adjoint(instruments)
    if not joint:
        a = a * np.eye(3)
        b = b * np.eye(3)
    singular = np.linalg.svd(a, compute_uv=False)
    # Right ridge inverse, scaled to give the three motor axes equal leverage.
    start = prior * scale.swapaxes(1, 2)
    gram = a @ adjoint(a) + ridge**2 * np.eye(3)
    update = np.linalg.solve(gram, a @ adjoint(b - start @ a))
    return (start + adjoint(update)) / scale.swapaxes(1, 2), singular


def transfer(plant, hz):
    q = np.exp(-2j * np.pi * hz[:, None] / plant.rate)
    p = plant.pole
    axis = (
        plant.gain
        * (1 - p)
        * q**plant.delay
        / (1 - p * q)
        * (1 + plant.lead * plant.rate * (1 - q))
    )
    return axis[:, :, None] * (np.eye(3) if plant.coupling is None else plant.coupling)


@dataclass
class Identification:
    plant: Plant
    hz: np.ndarray
    empirical: np.ndarray
    strength: np.ndarray
    smallest: np.ndarray


def identify(b, rate):
    signs = mixer(b)
    motor = project(signs, b[6:10])
    gyro = b[21:24]
    hz, u, y, r = transforms(motor, gyro, b[14:17], rate)
    _, direct, coh, power = spectrum(motor, gyro, rate)
    prior = direct.T[:, :, None] * np.eye(3)
    strength = abs((u * r.conj()).sum(-1)) ** 2 / np.maximum(
        (abs(u) ** 2).sum(-1) * (abs(r) ** 2).sum(-1), 1e-12
    )
    models = {}
    for method in METHODS:
        iv = method in ("iv", "mimo_iv")
        joint = method in ("mimo", "mimo_iv")
        response, sv = estimate(u, y, r if iv else u, prior, joint=joint)
        fits = []
        coupling = np.eye(3)
        for j in range(3):
            quality = coh[j]
            if iv:
                # Downweight frequencies where the pilot has little leverage.
                quality = quality * np.sqrt(0.05 + 0.95 * strength[:, j])
            fit = fit_axis(hz, response[:, j, j], quality, power[j], rate, j == 2)
            fits.append(fit)
            if joint:
                # A common pole and delay per output allow a causal 3-state observer.
                h = fit[-1]
                for i in range(3):
                    if i == j:
                        continue
                    w = quality**2 * np.sqrt(power[i] / power[i].max())
                    if iv:
                        w *= strength[:, i]
                    coupling[j, i] = np.clip(
                        (w * h.conj() * response[:, j, i]).real.sum()
                        / max(1.25 * (w * abs(h) ** 2).sum(), 1e-12),
                        -0.25,
                        0.25,
                    )
        plant = Plant.from_fit(signs, gyro, rate, fits, coupling if joint else None)
        models[method] = Identification(plant, hz, response, strength, sv[:, -1])
    return models


def controller(f, b, hz, signs):
    """Source-only effective P, I, D and mixer gains in motor percentage points."""
    n = b.shape[-1]
    bins = np.rint(hz * n / f.rate).astype(int)

    def fft(x):
        return np.fft.rfft((x - x.mean(-1, keepdims=True)) * np.hanning(n))[..., bins]

    def regress(x, y):
        return (x.conj() * y).sum(1) / np.maximum((abs(x) ** 2).sum(1), 1e-12)

    error = fft(b[14:17] - b[21:24])
    p = regress(error, fft(b[30:33]))
    i = regress(error, fft(b[24:27]))
    d = -regress(fft(b[21:24]), fft(b[27:30]))
    u = b[17:20]
    motor = project(signs, b[6:10])
    u = u - u.mean(-1, keepdims=True)
    scale = (motor * u).sum((1, 2)) / (u**2).sum((1, 2))
    if not np.all(scale > 0):
        raise ValueError("invalid mixer")
    return np.stack((p, i, d)) * scale[None, :, None]


def reclose(g, coeff, ratio):
    """Injection response with diagonal PI on error and D on measurement."""
    p, i, d = coeff * ratio.T[:, :, None]
    pi = (p + i).T
    lhs = np.eye(3) + g * (pi + d.T)[:, None, :]
    if np.any(np.linalg.cond(lhs) > 1e6):
        raise ValueError("singular feedback")
    return np.linalg.solve(lhs, g * pi[:, None, :])


def injection(plant, hz, coeff, ratio):
    # Forward difference y[k+1]-y[k] was used in identification.
    integ = 1 / (plant.rate * np.expm1(2j * np.pi * hz / plant.rate))
    return reclose(transfer(plant, hz) * integ[:, None, None], coeff, ratio)
