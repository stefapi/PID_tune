"""V16: free-flight calibration, gain diagnostics and held-out CHIRP checks."""

import argparse
import csv
from dataclasses import asdict
from pathlib import Path

import numpy as np
from separation import automatic, identify, reconstruct
from study_multiflight import compatible, load, references
from study_temporal import metrics
from timing import train


def slope(y, x):
    return float(np.sum(y * x) / np.sum(x * x))


def evaluate(src, dst, model, sep, same):
    p = src.profile
    q = dst.profile
    keys = np.unique(dst.groups)
    mid = len(keys) // 3
    scale = q.pid / p.pid
    meta = {
        "source": p.name,
        "target": q.name,
        "axis": p.axis,
        "mode": "standalone" if same else "transfer",
        "changed": int(np.any(scale != 1)),
    }
    start = len(keys) // 6 if same else 0
    early = (dst.groups >= keys[start]) & (dst.groups < keys[mid])
    late = dst.groups >= keys[mid]
    obs, pred, rpm, motor = reconstruct(model, sep, dst.blocks, scale)
    diag = {
        **meta,
        "motor_gain": slope(rpm[early], motor[early]),
        "joint_gain": slope(obs[early], pred["v15"][early]),
        "feedback_residual": slope(obs[early], pred["feedback"][early]),
        "physical_gain": slope(obs[early], pred["physical"][early]),
        "available_groups": mid - start,
    }
    variants = {
        k: v for k, v in pred.items() if not same or k in ("v15", "physical", "closed")
    }
    variants["v15_fixed"] = pred["v15"] * diag["joint_gain"]
    for key in ("v15",) if same else ("v15", "feedback"):
        cal = automatic(dst.groups[early], obs[early], pred[key][early])
        diag.update({key + "_" + k: v for k, v in asdict(cal).items()})
        variants[key + "_auto"] = pred[key] * cal.gain
        diag[key + "_validated"] = False
        validation = early & (dst.groups >= keys[start + min(cal.groups, mid - start)])
        if cal.accepted and len(np.unique(dst.groups[validation])) >= 2:
            x, y = pred[key][validation], obs[validation]
            if np.linalg.norm(y - cal.gain * x) < np.linalg.norm(y - x):
                diag[key + "_validated"] = True
                variants[key + "_validated"] = pred[key] * cal.gain
                continue
        variants[key + "_validated"] = pred[key]
    rows = []
    for label, v in variants.items():
        score = metrics(obs[late], v[late])
        rows.append(
            {
                **meta,
                "variant": label,
                "windows": int(late.sum()),
                "whole_explained": 100 * (1 - np.sum((obs - v) ** 2) / np.sum(obs**2))
                if not same and label in pred
                else None,
                "explained": 100 - score["relative"] ** 2 / 100,
                **score,
            }
        )
    return diag, rows


def sweep_scores(frozen, refs):
    for p, q, hz, initial, pred in frozen:
        if (q.name, q.axis) not in refs or (p.name, p.axis) not in refs:
            continue
        f, h = refs[q.name, q.axis]
        g, base = refs[p.name, p.axis]
        if not np.allclose(f, hz, rtol=0.0002) or not np.allclose(g, hz):
            raise ValueError("grid")
        mask = np.isfinite(h) & np.isfinite(base)
        if not mask.any():
            continue
        for key, z in pred.items():

            def error(a, b, mask=mask):
                return 100 * np.linalg.norm((a - b)[mask]) / np.linalg.norm(b[mask])

            changed = np.any(q.pid != p.pid)
            yield {
                "source": p.name,
                "target": q.name,
                "axis": p.axis,
                "changed": int(changed),
                "method": key,
                "bins": int(mask.sum()),
                "absolute": error(z, h),
                "unchanged": error(initial[key], h),
                "delta": error(z - initial[key], h - base) if changed else None,
            }


def study(*, free_only=False):
    flights, sessions = load()
    diagnostics = []
    rows = []
    frozen = []
    for src in flights:
        p = src.profile
        for same in (True, False):
            pool = [src] if same else [d for d in flights if compatible(p, d.profile)]
            if not pool:
                continue
            if same:
                keys = np.unique(src.groups)
                train_mask = src.groups < keys[len(keys) // 6]
            else:
                train_mask = src.groups % 5 < 3
            model = train(src, sessions[p.name], mask=train_mask)
            sep = identify(src.blocks[:, train_mask], p.rate)
            for dst in pool:
                diag, scores = evaluate(src, dst, model, sep, same)
                diagnostics.append(diag)
                rows.extend(scores)
                if not same:
                    q = dst.profile
                    frozen.append(
                        (
                            p,
                            q,
                            sep.hz,
                            sep.injection(np.ones(3)),
                            sep.injection(q.pid / p.pid),
                        )
                    )
    sweeps = [] if free_only else list(sweep_scores(frozen, references(sessions)))
    return diagnostics, rows, sweeps


def write(folder, *, free_only=False):
    for name, rows in zip(
        ("gain", "separation", "injection"), study(free_only=free_only), strict=True
    ):
        if not rows:
            continue
        with (folder / f"{name}.csv").open("w", newline="") as stream:
            w = csv.DictWriter(
                stream,
                fieldnames=list(dict.fromkeys(k for row in rows for k in row)),
                lineterminator="\n",
            )
            w.writeheader()
            for row in rows:
                w.writerow(
                    {
                        k: (round(float(v), 6) if np.isfinite(v) else "")
                        if isinstance(v, (float, np.floating))
                        else v
                        for k, v in row.items()
                    }
                )


if __name__ == "__main__":
    folder = Path(__file__).resolve().parents[1] / "build"
    folder.mkdir(exist_ok=True)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--free-only", action="store_true", help="skip CHIRP scoring")
    write(folder, free_only=parser.parse_args().free_only)
