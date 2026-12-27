"""Optimise on Acro, then check held-out gestures and genuine AOS profile changes."""

import csv
import sys
from contextlib import closing

import numpy as np
from propulsion import FIELDS
from robust import assess, ensemble, grid
from study_closed_loop import AOS, ROOT, delta_score, reference
from study_uncertainty import assess as prepare
from uncertainty import upper_bounds

from pid_tune.analysis import chirp
from pid_tune.analysis.explorer import Traces
from pid_tune.blackbox.settings import AXES
from pid_tune.importer import Library


def selection_data(record, models, pid):
    scales = grid(pid)

    def subset(fold):
        return record.blocks[:, (record.groups % 5 == fold) & record.active()]

    val = subset(3)
    test = subset(4)
    row = {
        "source": record.name,
        "target": record.name,
        "axis": record.axis,
        "models": len(models),
        "candidates": len(scales) - 1,
        "validation": val.shape[1],
        "test": test.shape[1],
        "base_radius": max(m.radius() for m in models),
    }
    if row["base_radius"] >= 1:
        return dict(row, status="unstable baseline"), scales, None
    if min(val.shape[1], test.shape[1]) < 3:
        return dict(row, status="few windows"), scales, None
    scores = assess(models, val, scales, np.expm1(record.fit.predict(val)), 7)
    row["status"] = "evaluated"
    return row, scales, scores


def experiment(record, models, pid):
    row, scales, scores = selection_data(record, models, pid)
    if scores is None:
        return row, None
    selected = [scores.choose(nominal=True), scores.choose()]
    frozen = scales[[0, *selected]]
    for idx, (mode, choice) in enumerate(
        zip(("nominal", "robust"), selected, strict=True), start=1
    ):
        row[mode + "_change"] = int(choice != 0)
        if not choice:
            continue
        row[mode + "_validation"] = scores.gains()[:, choice].min()
    row.update(check(record, models, frozen))
    return row, frozen


def check(record, models, frozen, modes=("nominal", "robust")):
    test = record.blocks[:, (record.groups % 5 == 4) & record.active()]
    row = {"test": test.shape[1]}
    pred = record.fit.predict(test)
    held = assess(models, test, frozen, np.expm1(pred), (17, 23, 31, 43))
    stress = None
    if record.bound is not None:
        limit = upper_bounds(pred, record.bound["v4"])[:, 1]
        stress = assess(models, test, frozen, np.expm1(limit), (17, 23, 31, 43))
    for idx, mode in enumerate(modes, start=1):
        changed = bool(np.any(frozen[idx] != 1))
        row[mode + "_change"] = int(changed)
        if not changed:
            continue
        row[mode + "_d_pct"] = 100 * np.max(
            (held.effort[:, idx] - held.effort[:, 0])
            / np.maximum(held.effort[:, 0], 1e-12)
        )
        row[mode + "_clip_pp"] = 100 * np.max(held.clip[:, idx] - held.clip[:, 0])
        row[mode + "_test"] = held.gains()[:, idx].min()
        row[mode + "_pass"] = int(
            held.admissible()[:, idx].all() and held.gains()[:, idx].min() >= 0.1
        )
        if stress is not None:
            row[mode + "_stress"] = stress.gains()[:, idx].min()
            row[mode + "_stress_pass"] = int(
                stress.admissible()[:, idx].all()
                and stress.gains()[:, idx].min() >= 0.1
            )
    return row


def compare(name, target, axis, source, destination):
    models, pid, hz, a = source
    _, other, freq, b = destination
    if not np.allclose(freq, hz, rtol=0.0002):
        raise ValueError("cadence")
    band = (hz >= 5) & (hz <= 60)
    valid = np.isfinite(b[band]) & (abs(b[band]) > 1e-9)
    scale = other / pid
    changes = np.array(
        [m.transfer(hz[band], scale)[1] - m.transfer(hz[band])[1] for m in models]
    )
    center = changes.mean(0)

    def score(delta):
        return delta_score(a[band], b[band], 0, delta, valid)

    return {
        "source": name,
        "target": target,
        "axis": axis,
        "status": "changed profile" if np.any(pid != other) else "same profile",
        "v4_delta": score(changes[0]),
        "ensemble_delta": score(center),
        "max_radius": max(m.radius(scale) for m in models),
    }


def study(*, run=experiment, replay=check, profiles_score=compare):
    cache = ROOT / "build/closed-loop"
    profiles = {}
    trials = {}
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            s = library.import_file(path)["sessions"][0]
            names = [f"{k}[{i}]" for i in range(3) for k in FIELDS] + [
                f"{k}[{i}]" for i in range(4) for k in ("motorPercent", "eRPM")
            ]
            data = Traces(cache / s["arrow"], s, [*names, "motorMargin"])
            for j, axis in enumerate(AXES):
                if not all(f"{k}[{j}]" in data.values for k in FIELDS):
                    print(path.name, axis, "channels", file=sys.stderr)
                    continue
                record, _ = prepare(path.name, data, j, details=True)
                pid = np.array(
                    [s["parameters"][axis + "PID"]["value"][k] for k in "PID"]
                )
                try:
                    models = ensemble(record, s)
                    row, frozen = run(record, models, pid)
                except ValueError as exc:
                    yield {
                        "source": path.name,
                        "target": path.name,
                        "axis": axis,
                        "status": str(exc),
                    }
                    continue
                yield row
                trials[path.name, axis] = (record, models, pid, frozen)
                if path.name in AOS and axis != "yaw":
                    freq = np.fft.rfftfreq(
                        record.blocks.shape[-1], 1 / s["measured_hz"]
                    )
                    samples = np.stack(
                        [data.values[f"{k}[{j}]"] for k in FIELDS]
                    ).astype(float)
                    profiles[path.name, axis] = (models, pid, freq, s, samples)
    # Freeze the source decisions and replay them on independently fitted targets.
    for (name, axis), (src, _, pid, frozen) in trials.items():
        if frozen is None or not all(src.identity):
            continue
        for (target, other), (dst, models, gains, _) in trials.items():
            if (
                target == name
                or axis != other
                or src.identity != dst.identity
                or not np.array_equal(pid, gains)
            ):
                continue
            if (dst.active() & (dst.groups % 5 == 4)).sum() < 3 or any(
                m.radius() >= 1 for m in models
            ):
                continue
            yield {
                "source": name,
                "target": target,
                "axis": axis,
                "status": "transfer",
                **replay(dst, models, frozen),
            }
    # Only the independent check below can see CHIRP responses.
    refs = {}
    for (name, axis), (models, pid, freq, s, samples) in profiles.items():
        sweeps = chirp.analyze_session(cache, s)
        h, _ = reference(
            [q for q in sweeps if q.axis == axis and not q.reason], samples
        )
        refs[name, axis] = (models, pid, freq, h)
    for (name, axis), source in refs.items():
        for target in AOS:
            if target != name and (target, axis) in refs:
                yield profiles_score(name, target, axis, source, refs[target, axis])


if __name__ == "__main__":
    rows = list(study())
    w = csv.DictWriter(
        sys.stdout,
        fieldnames=list(dict.fromkeys(k for row in rows for k in row)),
        lineterminator="\n",
    )
    w.writeheader()
    for row in rows:
        w.writerow(
            {
                k: round(float(v), 6) if isinstance(v, float) else v
                for k, v in row.items()
            }
        )
