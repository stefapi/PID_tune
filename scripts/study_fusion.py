"""V17. Freeze every choice and transfer forecast before loading validation CHIRPs."""

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from differential import spectra
from fusion import anchored, changes, choose, combined, replicas
from hybrid import improvement
from robust import assess, ensemble, grid
from study_multiflight import compatible, load, references
from study_uncertainty import prepare_record

from pid_tune.blackbox.settings import AXES


@dataclass
class Plan:
    flight: object
    models: list
    scales: np.ndarray
    gains: np.ndarray
    safe: np.ndarray
    choices: dict
    transfers: list
    record: object
    bodies: list
    reason: str


def replay(record, bodies, mask, scales, seed):
    b = record.blocks[:, mask]
    return assess(bodies, b, scales, np.expm1(record.fit.predict(b)), seed)


def freeze(flight, session, flights):
    p = flight.profile
    b, g = flight.blocks, flight.groups
    train = g % 5 < 3
    models = replicas(b[:, train], g[train], p.rate)
    record = prepare_record(p.name, session, AXES.index(p.axis), b, g)
    reason = ""
    try:
        bodies = ensemble(record, session)
    except ValueError as exc:
        bodies = []
        reason = str(exc)
    validation = (g % 5 == 3) & record.active()
    scales = grid(p.pid)
    safe = np.zeros(len(scales), bool)
    if bodies:
        scores = replay(record, bodies, validation, scales, 7)
        safe = scores.admissible().all(0) & (scores.gains().min(0) >= -2)
        if not safe[0]:
            safe[:] = False
            reason = "invalid baseline"
    _, fft = spectra(b[:, validation], p.rate)
    variants = {k: [] for k in ("v8", "v16", "equal", "v17")}
    for s in scales:
        w, _ = changes(models, s)
        for key, weight in (("v8", 1.0), ("v16", 0.0), ("equal", 0.5), ("v17", w)):
            variants[key].append(
                [combined(m, fft, s, weight).scores(fft[0]) for m in models]
            )
    choices = {k: choose(np.array(v), safe) for k, v in variants.items()}
    gains = np.array(variants["v17"])
    transfers = []
    for other in flights:
        q = other.profile
        if compatible(p, q):
            w, delta = changes(models, q.pid / p.pid)
            initial = models[0].injection(np.ones(3))
            a, b = initial["v8"], initial["closed"]
            starts = {
                "v8": a,
                "v16": b,
                "equal": (a + b) / 2,
                "v17": w * a + (1 - w) * b,
            }
            transfers.append((q, w, delta, starts))
    return Plan(
        flight,
        models,
        scales,
        gains,
        safe,
        choices,
        transfers,
        record,
        bodies,
        reason,
    )


def transfers(plan, refs):
    p = plan.flight.profile
    for q, w, delta, starts in plan.transfers:
        if (p.name, p.axis) not in refs or (q.name, q.axis) not in refs:
            continue
        f, base = refs[p.name, p.axis]
        g, target = refs[q.name, q.axis]
        if not np.allclose(f, g, rtol=0.0002):
            raise ValueError("grid")
        mask = np.isfinite(base) & np.isfinite(target)
        observed = (target - base)[mask]
        for name, d in delta.items():
            valid = np.isfinite(d[mask]).all()
            predicted = d[mask] if valid else np.zeros_like(observed)
            yield {
                "source": p.name,
                "target": q.name,
                "axis": p.axis,
                "method": name,
                "changed": int(np.any(p.pid != q.pid)),
                "valid": int(valid),
                "bins": int(mask.sum()),
                "weight_v8": w[mask].mean() if name == "v17" else None,
                "predicted_band": improvement(starts[name][mask], predicted),
                "observed_band": improvement(base[mask], observed),
                "delta_error": 100
                * np.linalg.norm(observed - predicted)
                / np.linalg.norm(observed),
            }


def results(plan, refs):
    flight = plan.flight
    p = flight.profile
    mask = (flight.groups % 5 == 4) & plan.record.active()
    hz, fft = spectra(flight.blocks[:, mask], p.rate)
    y = fft[1]
    base = combined(plan.models[0], fft, np.ones(3), 0.5)
    meta = {"source": p.name, "axis": p.axis}
    summary = {
        **meta,
        "test_windows": len(y),
        "residual_pct": 100 * np.linalg.norm(base.residual) / np.linalg.norm(y),
        "pilot_pct": 100 * np.linalg.norm(base.pilot) / np.linalg.norm(y),
        "alternatives": len(plan.scales) - 1,
        "safe": int(plan.safe[1:].sum()),
        "reason": plan.reason,
        **plan.choices,
    }
    rows = []
    ref = refs.get((p.name, p.axis))
    if ref is not None:
        f, h = ref
        if not np.allclose(f, hz):
            raise ValueError("grid")
        valid = np.isfinite(h)
        c = plan.models[0].controller[:2, valid].sum(0)
        pilot = h[valid] * (fft[0][:, valid] + fft[5][:, valid] / c)
        summary["pilot_error"] = (
            100 * np.linalg.norm(base.pilot[:, valid] - pilot) / np.linalg.norm(pilot)
        )
        summary["residual_reference_pct"] = (
            100 * np.linalg.norm(y[:, valid] - pilot) / np.linalg.norm(y[:, valid])
        )
    indices = np.flatnonzero(plan.safe)
    if len(indices) > 1:
        scores = replay(
            plan.record, plan.bodies, mask, plan.scales[indices], (17, 23, 31, 43)
        )
        safe = scores.admissible().all(0) & (scores.gains().min(0) >= -2)
        for k, j in enumerate(indices):
            if not j:
                continue
            s = plan.scales[j]
            worst = plan.gains[j].min(0)
            row = {
                **meta,
                "candidate": j,
                "selected": int(plan.choices["v17"] == j),
                "methods": " ".join(k for k, v in plan.choices.items() if v == j),
                "test_clip_pp": 100 * np.max(scores.clip[:, k] - scores.clip[:, 0]),
                "test_d_pct": 100
                * np.max(scores.effort[:, k] / scores.effort[:, 0] - 1),
                "test_tracking": scores.gains()[:, k].min(),
                "floor": plan.gains[j].mean(1).min(),
                "band": worst[0],
                "pilot": worst[1],
                "residual": worst[2],
                "test_safe": int(safe[k]),
            }
            if ref is not None:
                test = anchored(plan.models[0], h, fft, s)
                row.update(
                    test_band=test[0],
                    test_pilot=test[1],
                    test_residual=test[2],
                    test_mean=test.mean(),
                    passed=int(safe[k] and (test >= -2).all() and test.mean() >= 0.1),
                )
            rows.append(row)
    return summary, rows


def study(free_only=False):
    flights, sessions = load()
    plans = [freeze(f, sessions[f.profile.name], flights) for f in flights]
    refs = {} if free_only else references(sessions)
    summary = []
    candidates = []
    pairs = []
    for plan in plans:
        meta, rows = results(plan, refs)
        summary.append(meta)
        candidates.extend(rows)
        if refs:
            pairs.extend(transfers(plan, refs))
    return summary, candidates, pairs


def write(folder, free_only=False):
    for name, rows in zip(
        ("responses", "relative", "fusion"), study(free_only), strict=True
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--free-only", action="store_true")
    folder = Path(__file__).resolve().parents[1] / "build"
    folder.mkdir(exist_ok=True)
    write(folder, parser.parse_args().free_only)
