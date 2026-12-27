"""V29. Local schedules, blind AOS profile changes and structural uncertainty."""

import csv
from contextlib import closing

import numpy as np
from hybrid import improvement
from joint_loop import signals
from regimes import features, gains, train
from study_closed_loop import AOS
from study_instrumental import compare
from study_joint_loop import spread
from study_multiflight import references
from study_quad import AXES, ROOT, load

from pid_tune.importer import Library

FILES = ("regime_local", "regime_support", "regime_changes", "regime_uncertainty")


def local_test(f):
    b = f.b[:, f.groups % 5 < 3]
    test = f.b[:, f.groups % 5 == 4]
    m = train(f, b)
    r, y, u, _ = signals(test, f.rate, m.hz, m.signs)
    scores, support = [], []
    for name, pred in m.predict(features(f, test)).items():
        measured = np.stack((y, u))
        err = (
            100
            * np.linalg.norm(measured - pred * r, axis=(2, 3))
            / np.linalg.norm(measured, axis=(2, 3))
        )
        for j, axis in enumerate(AXES):
            scores.append(
                {
                    "flight": f.name,
                    "axis": axis,
                    "method": name,
                    "gyro": err[0, j],
                    "motor": err[1, j],
                }
            )
    _, slope = gains(f, b, m.signs, f.pid)
    for k in range(3):
        mask = m.labels == k
        for j, axis in enumerate(AXES):
            support.append(
                {
                    "flight": f.name,
                    "axis": axis,
                    "level": k,
                    "windows": mask.sum(),
                    "fallback": int(m.loops[k + 1] is m.loops[0]),
                    "throttle": m.x[mask, 0].mean(),
                    "rpm": m.x[mask, 1].mean(),
                    "activity_log": m.x[mask, 2].mean(),
                    "p_factor": m.factors[0, j, mask].mean(),
                    "d_factor": m.factors[2, j, mask].mean(),
                    "authority": slope[j, mask].mean(),
                }
            )
    return scores, support


def pair(f, b, m, pid):
    if np.any(f.pid <= 0) or np.any(pid <= 0):
        raise ValueError("inactive profile gain")
    start = m.injection(np.ones((3, 3)), m.factors)
    end = m.injection(pid / f.pid, gains(f, b, m.signs, pid)[0])
    return {k: (start[k], end[k]) for k in start}


def profile(m, f, b, pid):
    return m.injection(pid / f.pid, gains(f, b, m.signs, pid)[0])["combined"]


def band(curves):
    start, end = curves
    return np.array(
        [improvement(start[:, j, j], (end - start)[:, j, j]) for j in range(3)]
    )


def freeze(flights):
    plans, replicas, calibration = [], {}, {}
    banks = {}
    for name in AOS:
        f = flights[name]
        subsets = []
        for group in np.array_split(np.unique(f.groups), 5):
            b = f.b[:, ~np.isin(f.groups, group)]
            subsets.append((b, train(f, b)))
        banks[name] = train(f, f.b), subsets
    for name in AOS:
        f = flights[name]
        m, subsets = banks[name]
        for target in AOS:
            if target == name:
                continue
            witness = flights[next(n for n in AOS if n not in (name, target))]
            pid = flights[target].pid
            curves = pair(f, f.b, m, pid)
            plans.append((name, target, f.pid, pid, m.hz, curves))
            replicas[name, target] = [
                pair(f, b, sub, pid)["combined"] for b, sub in subsets
            ]
            # Both banks simulate the same two profiles, irrespective of the
            # witness's actual starting PID. No target signals or sweep masks.
            independent = []
            for b, sub in banks[witness.name][1]:
                independent.append(
                    band(
                        (profile(sub, witness, b, f.pid), profile(sub, witness, b, pid))
                    )
                )
            center = band(curves["combined"])
            between = np.quantile(abs(np.stack(independent) - center), 0.9, axis=0)
            model_gap = np.maximum.reduce(
                [abs(band(v) - center) for v in curves.values()]
            )
            for j, axis in enumerate(AXES):
                calibration[name, target, axis] = (
                    witness.name,
                    int(np.any(f.pid[j] != witness.pid[j])),
                    between[j],
                    model_gap[j],
                )
    return plans, replicas, calibration


def uncertainty(plans, replicas, calibration, refs):
    selected = [(*p[:-1], {"selected": p[-1]["combined"]}) for p in plans]
    for row in spread(selected, replicas, refs):
        witness, changed, between, gap = calibration[
            row["source"], row["target"], row["axis"]
        ]
        floor = max(between, gap)
        radius = np.hypot(row["jackknife_se"], floor)
        low, high = row["predicted"] - radius, row["predicted"] + radius
        yield {
            **row,
            "witness": witness,
            "witness_changed": changed,
            "between": between,
            "model_gap": gap,
            "structural": floor,
            "adjusted_low": low,
            "adjusted_high": high,
            "adjusted_covered": int(low <= row["observed"] <= high),
            "direction_resolved": int(row["changed"] and changed and low * high > 0),
        }


def study():
    flights = {f.name: f for f in load(battery=True)}
    local, support = [], []
    for f in flights.values():
        scores, rows = local_test(f)
        local.extend(scores)
        support.extend(rows)
    plans, replicas, calibration = freeze(flights)
    with closing(Library(ROOT / "build/closed-loop")) as library:
        sessions = {
            n: library.import_file(ROOT / "data/blackbox/chirp" / n)["sessions"][0]
            for n in AOS
        }
    refs = references(sessions)
    return (
        local,
        support,
        list(compare(plans, refs)),
        list(uncertainty(plans, replicas, calibration, refs)),
    )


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
