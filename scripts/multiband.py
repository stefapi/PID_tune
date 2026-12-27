"""V31. Band-constrained minimax search with diagonal branch bounds."""

from itertools import product

import numpy as np
from lpv import EYE, close, ratios, scenarios


def bands(hz):
    masks = (hz <= 20, (hz > 20) & (hz <= 40), hz > 40)
    if not all(m.any() for m in masks):
        raise ValueError("empty frequency band")
    return masks


def measures(ensemble, ratio, masks):
    h, u, s = close(*ensemble, ratio)
    power = (abs(EYE - h) ** 2).sum(2)
    errors = np.stack([power.sum(1), *(power[:, m].sum(1) for m in masks)])
    return (
        np.sqrt(errors),
        np.linalg.norm(u, axis=(1, 2)),
        np.linalg.svd(s, compute_uv=False)[..., 0].max(1),
    )


class Experiment:
    def __init__(self, bank, original, reference, subdivisions=2):
        self.masks = bands(bank.hz)
        self.reference = reference
        self.original = original
        self.ensemble = scenarios(bank, subdivisions)
        self.base = measures(self.ensemble, ratios(original, reference), self.masks)
        self.n = len(self.ensemble[0]) // 2

    def evaluate(self, target):
        e, u, s = measures(self.ensemble, ratios(self.original, target), self.masks)
        gain = 100 * (1 - e / self.base[0])
        active = 3 if not np.array_equal(target[2], self.reference[2]) else 2
        return np.array(
            [
                gain[0, :, :active].min(),
                *(gain[1:, :, :active].min((1, 2))),
                gain[0, :, 2].min(),
                100 * (u / self.base[1] - 1).max(),
                100 * (s / self.base[2] - 1).max(),
            ]
        )

    def bound(self, axis, values):
        # The first half of the scenarios is diagonal. Other axes cannot
        # rescue a rejection here, even if the MIMO model performs better.
        g, pid, _ = self.ensemble
        a = g[: self.n, :, axis, axis]
        original = self.original[axis]
        scale = np.divide(
            values, original, out=np.ones_like(values, float), where=original != 0
        )
        p, i, d = np.moveaxis(
            pid[None, : self.n, :, axis] * scale[:, None, :, None], 2, 0
        )
        u = (p + i) / (1 + a * (p + i + d))
        power = abs(1 - a * u) ** 2
        e = np.sqrt(
            np.stack(
                [power.sum(-1), *(power[..., m].sum(-1) for m in self.masks)], axis=1
            )
        )
        gains = 100 * (1 - e / self.base[0][None, :, : self.n, axis])
        effort = 100 * (np.linalg.norm(u, axis=-1) / self.base[1][: self.n, axis] - 1)
        return np.column_stack(
            (gains[:, 0].min(1), gains[:, 1:].min((1, 2)), effort.max(1))
        )


def axis_options(experiments, base, axis):
    lo, hi = np.rint(np.array([0.95, 1.05])[:, None] * base[axis]).astype(int)
    values = np.array(
        list(product(*(range(a, b + 1) for a, b in zip(lo, hi, strict=True))))
    )
    stats = np.stack([exp.bound(axis, values) for exp in experiments])
    worst = stats[:, :, 0].min(0)
    valid = (
        (worst > 0.1) & (stats[:, :, 1].min(0) >= -1e-10) & (stats[:, :, 2].max(0) <= 5)
    )
    return len(values), sorted(
        [(w, tuple(v)) for w, v in zip(worst[valid], values[valid], strict=True)],
        reverse=True,
    )


def summarize(scores):
    low = np.min(scores, axis=0)
    high = np.max(scores, axis=0)
    return {
        "worst": low[0],
        "low": low[1],
        "middle": low[2],
        "high": low[3],
        "yaw": low[4],
        "effort": high[5],
        "peak": high[6],
        "passes": int(
            low[0] > 0.1
            and min(low[1:4]) >= -1e-10
            and low[4] >= -0.1
            and high[5] <= 5
            and high[6] <= 2
        ),
    }


def search(experiments, base, refinement=()):
    if not experiments or any(
        not np.array_equal(e.reference, base) for e in (*experiments, *refinement)
    ):
        raise ValueError("common reference required")
    (nr, roll), (npitch, pitch), (ny, yaw) = [
        axis_options(experiments, base, j) for j in range(3)
    ]
    # Allow unchanged yaw. Any proposed yaw change must also improve tracking.
    yaw.insert(0, (np.inf, tuple(base[2])))
    counts = {
        "space": nr * npitch * ny,
        "roll": len(roll),
        "pitch": len(pitch),
        "yaw_options": len(yaw) - 1,
        "evaluated": 0,
        "refined": 0,
        "dense_peak_veto": 0,
        "dense_band_veto": 0,
    }
    best = None
    floor = -np.inf
    for wr, r in roll:
        if wr < floor - 1e-9:
            break
        for wp, p in pitch:
            if wp < floor - 1e-9:
                break
            for wy, y in yaw:
                if wy < floor - 1e-9:
                    break
                candidate = np.array([r, p, y])
                score = summarize([exp.evaluate(candidate) for exp in experiments])
                counts["evaluated"] += 1
                if score["passes"] and refinement:
                    counts["refined"] += 1
                    score = summarize([exp.evaluate(candidate) for exp in refinement])
                    counts["dense_peak_veto"] += int(score["peak"] > 2)
                    counts["dense_band_veto"] += int(
                        min(score[k] for k in ("low", "middle", "high")) < -1e-10
                    )
                if score["passes"] and score["worst"] > floor + 1e-12:
                    best = candidate
                    floor = score["worst"]
    return best, counts
