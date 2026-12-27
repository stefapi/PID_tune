"""Audit the V32 transfer with the largest discrepancy on uniform load grids."""

import csv
from itertools import product

import numpy as np
from lpv import close, interpolate, ratios
from regimes import train
from study_physical import read
from study_quad import ROOT, load


def audit(bank, original, base, target, count):
    best = {"peak": -np.inf}
    points = np.linspace(0, 2, count)
    for coupled in (False, True):
        for x in np.array_split(points, (count + 255) // 256):
            w = np.stack([np.interp(x, np.arange(3), v) for v in np.eye(3)], axis=1)
            g, pid, ff = interpolate(bank, w, coupled)
            for gain, lag in [(1, 0), *product((0.9, 1.1), (0, 0.0005))]:
                plant = (
                    g * gain * np.exp(-2j * np.pi * bank.hz * lag)[None, :, None, None]
                )
                peaks = []
                for profile in (base, target):
                    s = close(plant, pid, ff, ratios(original, profile))[2]
                    peaks.append(np.linalg.svd(s, compute_uv=False)[..., 0])
                delta = 100 * (peaks[1].max(1) / peaks[0].max(1) - 1)
                j = delta.argmax()
                if delta[j] > best["peak"]:
                    best = {
                        "points": count,
                        "peak": float(delta[j]),
                        "load": float(x[j]),
                        "coupled": int(coupled),
                        "gain": gain,
                        "delay_ms": lag * 1000,
                        "frequency": float(bank.hz[peaks[1][j].argmax()]),
                    }
    return best


def study():
    rows = [
        r
        for r in read("stability_validation")
        if r["mode"] == "multiflight" and r["role"] == "test"
    ]
    case = max(rows, key=lambda r: float(r["peak"]) - float(r["fixed_peak"]))
    f = next(f for f in load(battery=True) if f.name == case["test"])
    base, target = [
        np.array(case[k].split(), int).reshape(3, 3) for k in ("base", "candidate")
    ]
    m = train(f, f.b)
    return [
        {"flight": f.name, **audit(m, f.pid, base, target, n)}
        for n in (21, 201, 1001, 10001)
    ]


if __name__ == "__main__":
    data = study()
    with (ROOT / "build/stability_convergence.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(data[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)
