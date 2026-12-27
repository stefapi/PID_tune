"""Freeze Acro sensitivity estimates before evaluating reserved sweeps."""

import argparse
import csv
import sys
from contextlib import closing
from dataclasses import dataclass

import numpy as np
from differential import (
    Analysis,
    Loop,
    family,
    fit,
    identify,
    medoid_index,
    regularize,
    smooth,
    spectra,
)
from propulsion import FIELDS, windows
from study_closed_loop import AOS, ROOT

from pid_tune.analysis import chirp
from pid_tune.analysis.explorer import Traces
from pid_tune.blackbox.settings import AXES
from pid_tune.importer import Library


@dataclass
class Source:
    name: str
    axis: str
    pid: np.ndarray
    hz: np.ndarray
    fit: Analysis
    count: int
    smooth: Analysis
    rotations: tuple[Loop, ...]
    acro: tuple[float | str, float | str]
    pooled: Loop


def acro(loop, fft):
    r, y, _, _, _, f = fft
    residual = loop.injection * r + loop.gain * f - y
    return (
        float(100 * np.linalg.norm(residual) / np.linalg.norm(y)) if np.any(y) else ""
    )


def sources():
    cache = ROOT / "build/closed-loop"
    records = {}
    sessions = {}
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            s = library.import_file(path)["sessions"][0]
            names = [f"{k}[{i}]" for i in range(3) for k in FIELDS] + [
                f"{k}[{i}]" for i in range(4) for k in ("motorPercent", "eRPM")
            ]
            data = Traces(cache / s["arrow"], s, [*names, "motorMargin"])
            sessions[path.name] = s
            for j, axis in enumerate(AXES):
                if not all(f"{k}[{j}]" in data.values for k in FIELDS):
                    continue
                pid = np.array(
                    [s["parameters"][axis + "PID"]["value"][k] for k in "PID"]
                )
                b, g = windows(data, j)
                train = g % 5 < 3
                hz, fft = spectra(b, s["measured_hz"])
                model = identify(fft[:, train], g[train])
                curves = family(hz)
                reg = regularize(model, curves)
                rotated = tuple(
                    smooth(fit(fft[:, (g - k) % 5 < 3]), curves) for k in range(1, 5)
                )
                held = (g % 5 == 4) & (b[0].std(1) >= 5)
                records[path.name, axis] = Source(
                    path.name,
                    axis,
                    pid,
                    hz,
                    model,
                    int(train.sum()),
                    reg,
                    (reg.main, *rotated),
                    (acro(model.main, fft[:, held]), acro(reg.main, fft[:, held])),
                    smooth(fit(fft), curves),
                )
    refs = {}
    for name, s in sessions.items():
        sweeps = chirp.analyze_session(cache, s)
        for axis in AXES:
            if (name, axis) not in records:
                continue
            q = [x for x in sweeps if x.axis == axis and not x.reason]
            ref = chirp.combine(q)
            if ref is None or len(q) != 2:
                raise ValueError("sweeps")
            freq = ref.curve.frequency
            keep = (freq >= 5) & (freq <= 60)
            if not np.allclose(freq[keep], records[name, axis].hz):
                raise ValueError("reference grid")
            refs[name, axis] = (
                ref.curve.transfer[keep],
                np.stack([sweep.curve.transfer[keep] for sweep in q]),
            )
    return records, refs


def compare(src, dst, a, b, repeats):
    if not np.allclose(src.hz, dst.hz, rtol=0.0002):
        raise ValueError("grid")
    scale = dst.pid / src.pid
    model = src.fit
    valid = np.isfinite(a) & np.isfinite(b) & (abs(b) > 1e-9)

    def score(y, x):
        if not np.isfinite(x[valid]).all():
            return ""
        norm = np.linalg.norm(y[valid])
        return 100 * np.linalg.norm((x - y)[valid]) / norm if norm > 1e-9 else ""

    delta, weight, se = model.predict(scale)
    reg, w, _ = src.smooth.predict(scale)
    observed = b - a
    rotations = [loop.variation(scale) for loop in src.rotations]
    idx = medoid_index(rotations)
    center = rotations[idx] if idx is not None else None
    rejected = not np.isfinite(reg).all()
    # Hold the common frequency mask and prediction fixed across all 2 x 2 pairs.
    repeat_scores = []
    if center is not None and np.any(scale != 1):
        for left in repeats[0]:
            for right in repeats[1]:
                repeat_scores.append(score(right - left, center))

    def policy(change):
        # A singular forecast abstains over the entire band, not just selected bins.
        return score(
            observed, change if np.isfinite(change).all() else np.zeros_like(change)
        )

    def tracking(h):
        return np.linalg.norm(1 - h[valid])

    predicted = src.smooth.main.injection

    def tracking_change(base, change):
        norm = tracking(base)
        return (
            100 * (tracking(base + change) / norm - 1)
            if norm > 1e-9 and np.isfinite(change[valid]).all()
            else ""
        )

    return {
        "source": src.name,
        "target": dst.name,
        "axis": src.axis,
        "train": src.count,
        "bins": int(valid.sum()),
        "changed": int(np.any(scale != 1)),
        "base": score(a, model.main.injection),
        "iv_base": score(a, model.iv.injection),
        "linear": score(observed, model.main.variation(scale, linear=True)),
        "iv": score(observed, model.iv.variation(scale)),
        "exact": score(observed, delta),
        "shrunk": score(observed, weight * delta),
        "smooth_base": score(a, src.smooth.main.injection),
        "smooth": score(observed, reg),
        "stable": score(observed, w * reg),
        "acro_raw": src.acro[0],
        "acro_smooth": src.acro[1],
        "abstain": int(rejected),
        "policy": policy(reg),
        "valid_rotations": sum(int(np.isfinite(z).all()) for z in rotations),
        "consensus": policy(center)
        if center is not None
        else score(observed, np.zeros_like(reg)),
        "pooled": policy(src.pooled.variation(scale)),
        "medoid": idx if idx is not None else "",
        "predicted_tracking_pct": tracking_change(predicted, reg)
        if not rejected
        else "",
        "consensus_tracking_pct": tracking_change(src.rotations[idx].injection, center)
        if idx is not None
        else "",
        "observed_tracking_pct": tracking_change(a, observed),
        "measured_delta_pct": score(a, b),
        **{f"rotation_{i}": policy(z) for i, z in enumerate(rotations[1:], start=1)},
        "repeat_best": min(repeat_scores)
        if repeat_scores and "" not in repeat_scores
        else "",
        "repeat_worst": max(repeat_scores)
        if repeat_scores and "" not in repeat_scores
        else "",
        "repeat_wins": sum(v != "" and v < 100 for v in repeat_scores)
        if repeat_scores
        else "",
        "coherent": int((valid & (model.main.coherence >= 0.5)).sum()),
        "supported": int((valid & (abs(delta) > 2 * se)).sum()),
    }


def details(src, dst, a, b):
    scale = dst.pid / src.pid
    changes = [loop.variation(scale) for loop in src.rotations]
    idx = medoid_index(changes)
    for k, hz in enumerate(src.hz):
        row = {
            "source": src.name,
            "target": dst.name,
            "axis": src.axis,
            "hz": hz,
            "coherence": src.fit.main.coherence[k],
            "medoid": idx if idx is not None else "",
        }
        for label, z in (
            ("measured", b[k] - a[k]),
            ("predicted", changes[idx][k] if idx is not None else np.nan),
        ):
            row[label + "_real"] = z.real if np.isfinite(z) else ""
            row[label + "_imag"] = z.imag if np.isfinite(z) else ""
        yield row


def study(*, frequencies=False):
    records, refs = sources()
    for (name, axis), src in records.items():
        targets = AOS if name in AOS and axis != "yaw" else [name]
        for target in targets:
            a, left = refs[name, axis]
            b, right = refs[target, axis]
            args = src, records[target, axis], a, b
            if frequencies:
                if target != name:
                    yield from details(*args)
            else:
                yield compare(*args, (left, right))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--frequencies",
        action="store_true",
        help="export complex interflight changes by frequency",
    )
    args = parser.parse_args()
    rows = list(study(frequencies=args.frequencies))
    w = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    for row in rows:
        w.writerow(
            {
                k: round(float(v), 9 if args.frequencies else 4)
                if isinstance(v, float)
                else v
                for k, v in row.items()
            }
        )
