"""V22. Freeze robust decisions before scoring any held-out gestures."""

import csv

import numpy as np
from physical import Physical, moment, signals, voltage
from study_quad import AXES, ROOT, allowed, choose, load, options, score


def ensemble(f):
    role = f.groups % 5
    return [
        Physical.fit(f.b[:, (role < 3) & (role != skip)], f.rate)
        for skip in (-1, 0, 1, 2)
    ]


def diagnostics(f, models):
    b = f.b[:, f.groups % 5 == 4]
    m = models[0]
    v = voltage(b, m.reference)
    train = f.b[:, f.groups % 5 < 3]
    delayed = Physical.fit(train, f.rate, delay_only=True)
    no_voltage = Physical.fit(train[:36], f.rate) if m.reference else m
    drives = []
    for ms in (10, 20, 50):
        length = round(ms * f.rate / 1000)
        starts = np.arange(round(0.004 * f.rate), b.shape[-1] - length, length)
        u = b[6:10, :, starts[:, None] + np.arange(length)].reshape(4, -1, length)
        x = b[10:14, :, starts].reshape(4, -1) / 1000
        y = b[10:14, :, starts + length].reshape(4, -1) / 1000
        old = f.body.motors.predict(u, x)
        linear = delayed.motors.predict(b, v, starts, length)
        nonlinear = no_voltage.motors.predict(b, v, starts, length)
        new = m.motors.predict(b, v, starts, length)
        for j in range(4):
            drives.append(
                {
                    "flight": f.name,
                    "battery": int(m.reference is not None),
                    "motor": j,
                    "ms": ms,
                    "tau_ms": -1000 / f.rate / np.log(m.motors.pole[j]),
                    "curvature": m.motors.curvature[j],
                    "voltage_power": m.motors.exponent[j],
                    "delay_ms": 1000 * m.motors.delay[j] / f.rate,
                    "spread_ms": 1000
                    * np.ptp([r.motors.delay[j] for r in models])
                    / f.rate,
                    "v21": 1000 * np.sqrt(np.mean((old[j] - y[j]) ** 2)),
                    "delay_only": 1000 * np.sqrt(np.mean((linear[j] - y[j]) ** 2)),
                    "no_voltage": 1000 * np.sqrt(np.mean((nonlinear[j] - y[j]) ** 2)),
                    "v22": 1000 * np.sqrt(np.mean((new[j] - y[j]) ** 2)),
                }
            )
    axes = []
    for model in (f.body, delayed, no_voltage, *models):
        if model is f.body:
            torque = moment(model.signs, b[10:14] / 1000, v, 2, 0)
            delays = [round(0.002 * f.rate)] * 3
        else:
            volts = voltage(b, model.reference)
            torque = np.stack(
                [
                    moment(model.signs, b[10:14] / 1000, volts, p, e)[j]
                    for j, (p, e) in enumerate(
                        zip(model.powers, model.exponents, strict=True)
                    )
                ]
            )
            delays = model.delays
        avg, d, y = signals(torque, b[21:24], f.rate, delays)
        g, l = model.gains[:, :, None]
        axes.append(1 - ((y - g * avg - l * d) ** 2).sum(1) / (y**2).sum(1))
    angular = []
    for j, axis in enumerate(AXES):
        angular.append(
            {
                "flight": f.name,
                "axis": axis,
                "power": m.powers[j],
                "voltage_power": m.exponents[j],
                "delay_ms": 1000 * m.delays[j] / f.rate,
                "spread_ms": 1000 * np.ptp([r.delays[j] for r in models]) / f.rate,
                "v21": axes[0][j],
                "delay_only": axes[1][j],
                "no_voltage": axes[2][j],
                "v22": axes[3][j],
                "min_r2": min(r[j] for r in axes[3:]),
                "max_r2": max(r[j] for r in axes[3:]),
            }
        )
    return drives, angular


def read(name):
    with (ROOT / "data/reference" / f"{name}.csv").open() as stream:
        return list(csv.DictReader(stream))


def study():
    flights = {f.name: f for f in load(battery=True)}
    models = {n: ensemble(f) for n, f in flights.items()}
    shortlist = read("windup")
    plans = []
    for row in read("quad"):
        if row["method"] != "joint":
            continue
        name, mode = row["target"], row["mode"]
        f = flights[name]
        sources = row["sources"].split()
        if mode == "transfer" and (name in sources or len(set(sources)) != 2):
            raise ValueError("target leakage")
        ids, candidates, _ = options(
            f, [r for r in shortlist if (r["target"], r["mode"]) == (name, mode)]
        )
        results = []
        for n in sources:
            s = flights[n]
            results.extend(
                score(s, candidates, s.groups % 5 == 3, m) for m in models[n]
            )
        choices = {
            "v21": ids.index(tuple(map(int, row["indices"].split()))),
            "nominal": choose(ids, results[::4])[0],
            "robust": choose(ids, results)[0],
        }
        plans.append((f, mode, sources, ids, candidates, results, choices))
    rows = []
    for f, mode, sources, ids, candidates, results, choices in plans:
        selected = sorted({0, *choices.values()})
        mask = f.groups % 5 == 4 if mode == "local" else np.ones(len(f.groups), bool)
        tests = [
            score(f, candidates[selected], mask, m) for n in sources for m in models[n]
        ]
        for method, j in choices.items():
            k = selected.index(j)
            rows.append(
                {
                    "flight": f.name,
                    "mode": mode,
                    "sources": " ".join(sources),
                    "method": method,
                    "indices": " ".join(map(str, ids[j])),
                    "models": len(results),
                    "selection_min": min(r[j, 3] for r in results),
                    "selection_max": max(r[j, 3] for r in results),
                    "test_min": min(r[k, 3] for r in tests),
                    "test_max": max(r[k, 3] for r in tests),
                    "worst_axis": min(r[k, :3].min() for r in tests),
                    "extra_d": max(r[k, 4] for r in tests),
                    "loss_pp": max(r[k, 5] for r in tests),
                    "nominal_pass": int(all(allowed(r)[k] for r in tests[::4]))
                    if j
                    else "",
                    "passed": int(all(allowed(r)[k] for r in tests)) if j else "",
                }
            )
    drives, angular = [], []
    for name, f in flights.items():
        d, a = diagnostics(f, models[name])
        drives.extend(d)
        angular.extend(a)
    return rows, drives, angular


if __name__ == "__main__":
    for name, rows in zip(("physical", "drive", "torque"), study(), strict=True):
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
