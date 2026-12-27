"""V30. Frozen operating points, coupled plant interpolation and minimax PID search."""

from itertools import product

import numpy as np
from regimes import partition

METHODS = ("local", "lpv", "mimo", "lpv_mimo")
EYE = np.eye(3)


def weights(bank, x, continuous):
    if not continuous:
        return EYE[partition(bank.x, x)[1]]
    center = bank.x.mean(0)
    scale = np.maximum(bank.x.std(0), 1e-8)

    def load(values):
        return ((values - center) / scale).mean(1)

    knots = load(np.stack([bank.x[bank.labels == k].mean(0) for k in range(3)]))
    if not np.all(np.diff(knots) > 0):
        raise ValueError("unresolved operating points")
    return np.stack([np.interp(load(x), knots, v) for v in EYE], axis=1)


def interpolate(bank, w, coupled):
    plants = []
    for loop, mimo in zip(bank.loops[1:], bank.mimo, strict=True):
        if coupled:
            diag = mimo.g.diagonal(axis1=1, axis2=2)
            if np.any(abs(diag) < 1e-12):
                raise ValueError("weak diagonal response")
            # V26 fits an input mixing matrix before each output dynamic.
            mixing = mimo.g / diag[:, :, None]
            plants.append(loop.g @ mixing)
        else:
            plants.append(loop.g)

    def blend(items):
        return np.tensordot(w, np.stack(items), axes=1)

    return (
        blend(plants),
        blend([m.pid for m in bank.loops[1:]]),
        blend([m.ff for m in bank.loops[1:]]),
    )


def close(g, pid, ff, ratio, pilot=False):
    """Batch of operating points. Final dimensions are frequency, output, input."""
    p, i, d = np.moveaxis(pid * ratio.T[:, :, None], -3, 0)
    k = (p + i + d).swapaxes(-1, -2)
    drive = (p + i + (ff if pilot else 0)).swapaxes(-1, -2)
    sensitivity = np.linalg.inv(EYE + g * k[..., None, :])
    if not np.isfinite(sensitivity).all() or abs(sensitivity).max() > 1e6:
        raise ValueError("ill-conditioned loop")
    h = (sensitivity @ g) * drive[..., None, :]
    u = EYE * drive[..., None, :] - k[..., :, None] * h
    return h, u, sensitivity


def models(bank, x):
    for method in METHODS:
        w = weights(bank, x, method.startswith("lpv"))
        yield method, interpolate(bank, w, method.endswith("mimo"))


def scenarios(bank, subdivisions=2):
    # Interpolate each adjacent pair. Independent gain and lag stress.
    points = np.linspace(0, 2, 2 * subdivisions + 1)
    w = np.stack([np.interp(points, np.arange(3), v) for v in EYE], axis=1)
    gs, cs, fs = [], [], []
    for coupled in (False, True):
        g, c, f = interpolate(bank, w, coupled)
        for gain, lag in [(1, 0), *product((0.9, 1.1), (0, 0.0005))]:
            gs.append(
                g * gain * np.exp(-2j * np.pi * bank.hz * lag)[None, :, None, None]
            )
            cs.append(c)
            fs.append(f)
    return tuple(np.concatenate(a) for a in (gs, cs, fs))


def metrics(ensemble, ratio):
    h, u, s = close(*ensemble, ratio)
    # Error for each excited input includes leakage to the other axes.
    return (
        np.linalg.norm(EYE - h, axis=(1, 2)),
        np.linalg.norm(u, axis=(1, 2)),
        np.linalg.svd(s, compute_uv=False)[..., 0].max(1),
    )


def assess(ensemble, baseline, ratio):
    e, u, s = metrics(ensemble, ratio)
    gains = 100 * (1 - e / baseline[0])
    effort = 100 * (u / baseline[1] - 1).max()
    peak = 100 * (s / baseline[2] - 1).max()
    worst = gains[:, :2].min()
    yaw = gains[:, 2].min()
    return {
        "worst": worst,
        "median": np.median(gains[:, :2]),
        "yaw": yaw,
        "effort": effort,
        "peak": peak,
        "passes": int(worst > 0.1 and yaw >= -0.1 and effort <= 5 and peak <= 2),
    }


def grid(pid):
    seen = set()
    for change in product((-0.05, 0, 0.05), repeat=3):
        candidate = pid.copy()
        candidate[:2] = np.rint(pid[:2] * (1 + np.array(change)))
        key = tuple(candidate.ravel())
        if key in seen or np.array_equal(candidate, pid):
            continue
        seen.add(key)
        yield candidate


def ratios(pid, target):
    if np.any((pid == 0) & (target != 0)):
        raise ValueError("inactive PID term")
    return np.divide(target, pid, out=np.ones_like(pid, float), where=pid != 0)


def search(bank, pid):
    ensemble = scenarios(bank)
    base = metrics(ensemble, np.ones((3, 3)))
    results = [
        (target, assess(ensemble, base, ratios(pid, target))) for target in grid(pid)
    ]
    eligible = [(i, r) for i, (_, r) in enumerate(results) if r["passes"]]
    best = max(
        eligible,
        key=lambda item: (item[1]["worst"], -item[1]["effort"]),
        default=(None, None),
    )[0]
    return results, best
