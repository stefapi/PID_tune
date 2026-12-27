"""V23. Fit only on training groups. Weight the four replicas on selection data."""

import csv
from itertools import chain

import numpy as np
from aerodynamics import Aero, decision, probabilities
from physical import voltage
from study_physical import ensemble, read
from study_quad import AXES, ROOT, allowed, choose, load, options, score


def prepare(f):
    role = f.groups % 5
    replicas = [
        Aero.learn(m, f.b[:, (role < 3) & (role != skip)], f.rate)
        for m, skip in zip(ensemble(f), (-1, 0, 1, 2), strict=True)
    ]
    b = f.b[:, role == 3]
    errors = []
    length = round(0.02 * f.rate)
    starts = np.arange(round(0.004 * f.rate), b.shape[-1] - length, length)
    target = b[10:14, :, starts + length].reshape(4, -1) / 1000
    for m in replicas:
        prediction = m.motors.predict(b, voltage(b, m.reference), starts, length)
        rmse = np.sqrt(np.mean((prediction - target) ** 2))
        r2 = m.evaluate(b, f.rate)[-1]
        errors.append([rmse, *np.sqrt(np.maximum(0, 1 - r2))])
    weights = probabilities(errors)
    rows = []
    for i, (m, e, w) in enumerate(zip(replicas, errors, weights, strict=True)):
        rows.append(
            {
                "flight": f.name,
                "omitted": i - 1,
                "weight": w,
                "motor_rmse": 1000 * e[0],
                "roll_nrmse": e[1],
                "pitch_nrmse": e[2],
                "yaw_nrmse": e[3],
                "torque_gain": m.yaw_gain,
                "reaction_gain": m.inertia,
                "torque_ms": m.delays[2] * 1000 / f.rate,
                "reaction_ms": m.yaw_delay * 1000 / f.rate,
            }
        )
    return replicas, weights, rows


def reconstruction(f, models):
    b = f.b[:, f.groups % 5 == 4]
    r = np.array([m.evaluate(b, f.rate) for m in models])
    for j, axis in enumerate(AXES):
        yield {
            "flight": f.name,
            "axis": axis,
            "v22": r[0, 0, j],
            "separate": r[0, 1, j],
            "aero": r[0, 2, j],
            "worst": r[:, 2, j].min(),
            "best": r[:, 2, j].max(),
        }


def study():
    flights = {f.name: f for f in load(battery=True)}
    calibrated = {n: prepare(f) for n, f in flights.items()}
    shortlist = read("windup")
    plans = []
    for row in read("physical"):
        if row["method"] != "robust":
            continue
        name, mode = row["flight"], row["mode"]
        f = flights[name]
        sources = row["sources"].split()
        if mode == "transfer" and (name in sources or len(set(sources)) != 2):
            raise ValueError("target leakage")
        ids, candidates, _ = options(
            f, [r for r in shortlist if (r["target"], r["mode"]) == (name, mode)]
        )
        results = []
        weights = []
        for n in sources:
            s = flights[n]
            models, w, _ = calibrated[n]
            results.append([score(s, candidates, s.groups % 5 == 3, m) for m in models])
            weights.append(w)
        weighted, p, u = decision(results, weights)
        equal = decision(results, [np.full(len(w), 1 / len(w)) for w in weights])[0]
        choices = {
            "v22": ids.index(tuple(map(int, row["indices"].split()))),
            "worst": choose(ids, list(chain.from_iterable(results)))[0],
            "equal": equal,
            "weighted": weighted,
        }
        plans.append((f, mode, sources, ids, candidates, weights, choices, p, u))
    rows = []
    for f, mode, sources, ids, candidates, weights, choices, p, u in plans:
        selected = sorted({0, *choices.values()})
        mask = f.groups % 5 == 4 if mode == "local" else np.ones(len(f.groups), bool)
        tests = [
            [score(f, candidates[selected], mask, m) for m in calibrated[n][0]]
            for n in sources
        ]
        _, actual, utility = decision(tests, weights)
        values = np.concatenate(tests)
        for label, j in choices.items():
            k = selected.index(j)
            rows.append(
                {
                    "flight": f.name,
                    "mode": mode,
                    "sources": " ".join(sources),
                    "method": label,
                    "indices": " ".join(map(str, ids[j])),
                    "selection_mass": p[j],
                    "selection_mean": u[j],
                    "test_mass": actual[k],
                    "test_mean": utility[k],
                    "test_min": values[:, k, 3].min(),
                    "test_max": values[:, k, 3].max(),
                    "worst_axis": values[:, k, :3].min(),
                    "extra_d": values[:, k, 4].max(),
                    "passed": int(all(allowed(r)[k] for r in values)) if j else "",
                }
            )
    return (
        rows,
        [r for f in flights.values() for r in reconstruction(f, calibrated[f.name][0])],
        [r for _, _, rows in calibrated.values() for r in rows],
    )


if __name__ == "__main__":
    for name, rows in zip(("aerodynamics", "angular", "weights"), study(), strict=True):
        with (ROOT / "build" / f"{name}.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=list(rows[0]), lineterminator="\n"
            )
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {
                        k: round(float(v), 7)
                        if isinstance(v, (float, np.floating))
                        else v
                        for k, v in row.items()
                    }
                )
