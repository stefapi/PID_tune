"""V28. Hold one AOS flight out, select on another, reserve sweeps for scoring."""

import csv
from contextlib import closing

import numpy as np
from hybrid import improvement
from joint_loop import choose, evaluate, fit, signals
from study_closed_loop import AOS
from study_instrumental import compare
from study_multiflight import references
from study_quad import AXES, ROOT, load

from pid_tune.importer import Library

FILES = ("joint_local", "joint_selection", "joint_changes", "joint_spread")


def local_test(f):
    train = f.groups % 5 < 3
    hz, signs, loops, params = fit(f, f.b[:, train])
    data = signals(f.b[:, f.groups % 5 == 4], f.rate, hz, signs)
    for method, score in evaluate(loops, np.ones((3, 3)), data).items():
        for j, axis in enumerate(AXES):
            x = params[method][j] if method in params else np.zeros(6)
            yield dict(
                flight=f.name,
                axis=axis,
                method=method,
                gyro=score[0, j],
                motor=score[1, j],
                **dict(zip(("plant", "p", "i", "d", "ff"), np.exp(x[:5]), strict=True)),
                delay_shift_ms=x[5],
            )


def pair(loops, ratio):
    return {k: (m.chirp(np.ones((3, 3))), m.chirp(ratio)) for k, m in loops.items()}


def freeze(flights):
    plans, selection, replicas = [], [], {}
    for name in AOS:
        f = flights[name]
        hz, signs, loops, _ = fit(f, f.b)
        subsets = [
            fit(f, f.b[:, ~np.isin(f.groups, g)])[2]
            for g in np.array_split(np.unique(f.groups), 5)
        ]
        for target in AOS:
            if target == name:
                continue
            witness = flights[next(n for n in AOS if n not in (name, target))]
            pid = flights[target].pid
            if np.any(f.pid <= 0) or np.any(pid <= 0):
                raise ValueError("inactive profile gain")
            scores = evaluate(
                loops, witness.pid / f.pid, signals(witness.b, witness.rate, hz, signs)
            )
            winner = choose(scores)
            for k, score in scores.items():
                selection.append(
                    {
                        "source": name,
                        "target": target,
                        "witness": witness.name,
                        "profile_change": int(np.any(witness.pid != f.pid)),
                        "method": k,
                        "gyro": score[0].mean(),
                        "motor": score[1].mean(),
                        "selected": int(k == winner),
                    }
                )
            curves = pair(loops, pid / f.pid)
            curves["selected"] = curves[winner]
            plans.append((name, target, f.pid, pid, hz, curves))
            replicas[name, target] = [
                pair({winner: m[winner]}, pid / f.pid)[winner] for m in subsets
            ]
    return plans, selection, replicas


def spread(plans, replicas, refs):
    for name, target, base, pid, _, curves in plans:
        for j, axis in enumerate(AXES):
            a = refs[name, axis][1]
            b = refs[target, axis][1]
            mask = np.isfinite(a) & np.isfinite(b)

            def gain(pair, mask=mask, j=j):
                h, t = (v[mask, j, j] for v in pair)
                return improvement(h, t - h)

            values = [gain(p) for p in replicas[name, target]]
            observed = improvement(a[mask], b[mask] - a[mask])
            yield {
                "source": name,
                "target": target,
                "axis": axis,
                "changed": int(np.any(base[j] != pid[j])),
                "predicted": gain(curves["selected"]),
                "observed": observed,
                "low": min(values),
                "high": max(values),
                "jackknife_se": np.std(values) * np.sqrt(len(values) - 1),
                "covered": int(min(values) <= observed <= max(values)),
            }


def study():
    flights = {f.name: f for f in load(battery=True)}
    local = [r for f in flights.values() for r in local_test(f)]
    plans, selection, replicas = freeze(flights)
    with closing(Library(ROOT / "build/closed-loop")) as library:
        sessions = {
            n: library.import_file(ROOT / "data/blackbox/chirp" / n)["sessions"][0]
            for n in AOS
        }
    refs = references(sessions)
    return (
        local,
        selection,
        list(compare(plans, refs)),
        list(spread(plans, replicas, refs)),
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
