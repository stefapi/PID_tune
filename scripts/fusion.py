"""V17. Paired delete-group uncertainty and relative closed-loop responses."""

from dataclasses import dataclass

import numpy as np
from separation import identify


def replicas(b, groups, rate):
    keys, ids = np.unique(groups, return_inverse=True)
    if len(keys) < 5:
        raise ValueError("insufficient groups")
    return [identify(b, rate), *(identify(b[:, ids % 5 != k], rate) for k in range(5))]


def weights(a, b):
    """Inverse jackknife variance with a common floor and finite-model fallback."""

    def variance(x):
        valid = np.isfinite(x).all(0)
        clean = np.where(valid, x, 0)[1:]
        return valid, (len(clean) - 1) * np.mean(
            abs(clean - clean.mean(0)) ** 2, axis=0
        )

    va, x = variance(a)
    vb, y = variance(b)
    floor = 0.05 * (x + y) + 1e-12
    return np.where(
        va & vb,
        (y + floor) / (x + y + 2 * floor),
        np.where(va, 1.0, np.where(vb, 0.0, np.nan)),
    )


def mix(a, b, w):
    return np.where(w == 0, b, np.where(w == 1, a, w * a + (1 - w) * b))


def changes(models, scale):
    a = np.stack([m.baseline.variation(scale) for m in models])
    b = np.stack(
        [
            m.injection(scale)["closed"] - m.injection(np.ones(3))["closed"]
            for m in models
        ]
    )
    w = weights(a, b)
    return w, {
        "v8": a[0],
        "v16": b[0],
        "equal": mix(
            a[0], b[0], np.where(np.isfinite(a[0]) & np.isfinite(b[0]), 0.5, w)
        ),
        "v17": mix(a[0], b[0], w),
    }


@dataclass
class Response:
    initial: np.ndarray
    changed: np.ndarray
    pilot: np.ndarray
    commanded: np.ndarray
    residual: np.ndarray
    disturbed: np.ndarray

    def scores(self, r):
        def gain(a, b):
            baseline = np.linalg.norm(a)
            if baseline <= 1e-12:
                return np.nan
            return 100 * (1 - np.linalg.norm(b) / baseline)

        return np.array(
            [
                gain(1 - self.initial, 1 - self.changed),
                gain(r - self.pilot, r - self.commanded),
                gain(self.residual, self.disturbed),
            ]
        )


def response(ctrl, gain, fft, scale):
    """Separate setpoint + logged FF from equivalent output disturbances."""
    r, y, _, _, _, ff = fft
    c = ctrl[0] + ctrl[1]
    p, i, d = np.asarray(scale)[:, None] * ctrl
    den = 1 + gain * (p + i + d - ctrl.sum(0))
    updated = np.divide(
        gain, den, out=np.full_like(gain, np.nan, dtype=complex), where=abs(den) >= 0.1
    )
    pilot = gain * (c * r + ff)
    residual = y - pilot
    return Response(
        gain * c,
        updated * (p + i),
        pilot,
        updated * ((p + i) * r + ff),
        residual,
        residual
        * np.divide(
            1, den, out=np.full_like(den, np.nan, dtype=complex), where=abs(den) >= 0.1
        ),
    )


def combined(m, fft, scale, w):
    a = response(m.controller, m.baseline.gain, fft, scale)
    b = response(
        m.controller, m.closed / (1 + m.closed * m.controller.sum(0)), fft, scale
    )
    return Response(
        *(mix(getattr(a, k), getattr(b, k), w) for k in Response.__annotations__)
    )


def anchored(model, h, fft, scale):
    mask = np.isfinite(h)
    ctrl = model.controller[:, mask]
    return response(ctrl, h[mask] / (ctrl[0] + ctrl[1]), fft[..., mask], scale).scores(
        fft[0][:, mask]
    )


def choose(gains, safe):
    # All folds must respect each loss limit, and the worst mean must improve.
    floor = gains.mean(2).min(1)
    ok = (
        safe
        & np.isfinite(gains).all((1, 2))
        & (gains >= -2).all((1, 2))
        & (floor >= 0.1)
    )
    ok[0] = False
    return int(np.argmax(np.where(ok, floor, -np.inf))) if ok.any() else 0
