"""V36. Stress the frozen PID front under changes in maneuver prevalence."""

import csv
from contextlib import closing

import numpy as np
from pid_risk import evaluate, events
from study_physical import read
from study_quad import ROOT, load
from wideband import Filters

from pid_tune.importer import Library

FILES = ("gesture_profiles", "gesture_mixes")
CLASSES = ("roll", "pitch", "gas", "quiet")


def gestures(b, cuts=None):
    roll, pitch = np.abs(b[14:16]).max(-1)
    peak = np.maximum(roll, pitch)
    span = np.ptp(b[20], axis=-1)
    if cuts is None:
        turn = np.median(peak)
        cuts = turn, np.median(span[peak <= turn])
    return np.where(
        peak > cuts[0], (pitch > roll).astype(int), 2 + (span <= cuts[1]).astype(int)
    ), cuts


def mixes(labels):
    base = np.arange(len(labels))
    yield "nominal", base
    for i, name in enumerate(CLASSES):
        subset = base[labels == i]
        if len(subset) >= 3:
            # Add approximately one training set, preserving equal within-class weights.
            yield (
                name,
                np.concatenate([base, np.tile(subset, round(len(base) / len(subset)))]),
            )


def winner(scores):
    """Prioritize joint feasibility then maximize worst tracking gain."""
    if not np.isfinite(scores).all():
        raise ValueError("invalid scenario")
    joint = np.stack([events(s)[:, 4] for s in scores])
    worst = scores[:, :, 0].min(0)
    return np.lexsort((-worst, -joint.sum(0)))[0], joint.all(0)


def study():
    archive = read("vibration_front")
    results, counts = [], []
    with closing(Library(ROOT / "build/closed-loop")) as library:
        for f in load(battery=True):
            session = library.import_file(ROOT / "data/blackbox/chirp" / f.name)[
                "sessions"
            ][0]
            current = Filters.read(session)
            filters = {s.cutoffs: s for s in current.grid()}
            rows = [r for r in archive if r["flight"] == f.name]
            options = [
                (
                    np.array(r["pid"].split(), int).reshape(3, 3),
                    filters[int(r["gyro_hz"]), int(r["d_hz"])],
                )
                for r in rows
            ]
            mask = f.groups % 5 < 3
            train, test = f.b[:, mask], f.b[:, ~mask]
            labels, cuts = gestures(train)

            def record(name, x, flight=f.name, cuts=cuts):
                counts.append(
                    dict(
                        flight=flight,
                        mix=name,
                        turn_dps=cuts[0],
                        span_pct=cuts[1],
                        **dict(zip(CLASSES, np.bincount(x, minlength=4), strict=True)),
                    )
                )

            samples = []
            for name, ix in mixes(labels):
                record(name, labels[ix])
                samples.append(evaluate(f, train[:, ix], current, options, 2))
            scores = np.stack(samples)
            nominal, _ = winner(scores[:1])
            robust, passed = winner(scores)
            record("test", gestures(test, cuts)[0])
            held = evaluate(f, test, current, options, 10)
            joint = events(held)[:, 4]
            for i, r in enumerate(rows):
                results.append(
                    {
                        **{k: r[k] for k in ("flight", "pid", "gyro_hz", "d_hz")},
                        "nominal": int(i == nominal),
                        "robust": int(i == robust),
                        "admissible": int(passed[i] and len(samples) == 5),
                        "nominal_gain": scores[0, i, 0],
                        "worst_gain": scores[:, i, 0].min(),
                        "max_noise": scores[:, i, 1].max(),
                        "max_peak": scores[:, i, 2].max(),
                        "test_gain": held[i, 0],
                        "test_joint": int(joint[i]),
                    }
                )
    return results, counts


if __name__ == "__main__":
    for name, rows in zip(FILES, study(), strict=True):
        with (ROOT / "build" / f"{name}.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=list(rows[0]), lineterminator="\n"
            )
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {
                        k: round(float(v), 9)
                        if isinstance(v, (float, np.floating))
                        else v
                        for k, v in row.items()
                    }
                )
