"""V24. Freeze the forecast gate on selection groups before opening held-out gestures."""

import csv

import numpy as np
from aerodynamics import Aero
from forecast import HORIZONS, METHODS, REGIMES, Predictor, samples
from physical import Physical
from study_physical import read
from study_quad import AXES, ROOT, load


def qualify(errors, groups):
    """Require 5% RMS improvement and wins in a majority of whole time groups."""
    unique = np.unique(groups)
    rms = np.sqrt(errors.mean(-1))
    wins = np.mean(
        [
            errors[-1][..., groups == g].mean(-1) < errors[0][..., groups == g].mean(-1)
            for g in unique
        ],
        axis=0,
    )
    ok = (
        (len(unique) >= 3) & (rms[0] > 1e-8) & (rms[-1] <= 0.95 * rms[0]) & (wins > 0.5)
    )
    return rms, wins, ok


def evaluate(model, f, mask):
    body, predictor = model
    s = samples(f, body, mask)
    error = (predictor.predict(s) - s.target) ** 2
    rms, wins, ok = qualify(error, s.groups)
    _, physical_wins, physical = qualify(error[[0, METHODS.index("physics")]], s.groups)
    rows = []
    for i, ms in enumerate(HORIZONS):
        for j, axis in enumerate(AXES):
            rows.append(
                {
                    "ms": ms,
                    "axis": axis,
                    "origins": len(s.groups),
                    "groups": len(np.unique(s.groups)),
                    **{name: rms[l, i, j] for l, name in enumerate(METHODS)},
                    "physics_wins": physical_wins[i, j],
                    "physics_pass": int(physical[i, j]),
                    "group_wins": wins[i, j],
                    "pass": int(ok[i, j]),
                }
            )
    regimes = []
    for j, name in enumerate(REGIMES):
        idx = s.regime == j
        if idx.any():
            for i, ms in enumerate(HORIZONS):
                rmse = np.sqrt(error[:, i][:, :, idx].mean((1, 2)))
                regimes.append(
                    {
                        "regime": name,
                        "ms": ms,
                        "origins": idx.sum(),
                        "groups": len(np.unique(s.groups[idx])),
                        "local_fit": int(predictor.support[j]),
                        **dict(zip(METHODS, rmse, strict=True)),
                    }
                )
    return rows, regimes, np.stack((ok, physical))


def learn(f):
    train = f.groups % 5 < 3
    b = f.b[:, train]
    body = Aero.learn(Physical.fit(b, f.rate), b, f.rate)
    return body, Predictor.fit(samples(f, body, train))


def study():
    flights = {f.name: f for f in load(battery=True)}
    models = {n: learn(f) for n, f in flights.items()}
    detailed = []
    regime_rows = []

    def audit(source, f, role, mask):
        rows, regimes, passed = evaluate(models[source], f, mask)
        info = {"source": source, "flight": f.name, "role": role}
        detailed.extend({**info, **row} for row in rows)
        regime_rows.extend({**info, **row} for row in regimes)
        return passed

    checks = {
        n: audit(n, f, "selection", f.groups % 5 == 3) for n, f in flights.items()
    }
    plans = []
    for r in read("aerodynamics"):
        if r["method"] != "weighted":
            continue
        name, mode = r["flight"], r["mode"]
        sources = r["sources"].split()
        if mode == "transfer" and (len(set(sources)) != 2 or name in sources):
            raise ValueError("invalid transfer")
        changed = np.array(list(map(int, r["indices"].split()))) != 0
        ok = np.logical_and.reduce([checks[n] for n in sources])
        accept = bool(changed.any() and ok[:, :, changed].all())
        plans.append((r, flights[name], sources, changed, ok, accept))
    decisions = []
    for r, f, sources, changed, ok, accept in plans:
        mode = r["mode"]
        mask = f.groups % 5 == 4 if mode == "local" else np.ones(len(f.groups), bool)
        test = np.logical_and.reduce([audit(n, f, mode, mask) for n in sources])
        decisions.append(
            {
                "flight": f.name,
                "mode": mode,
                "sources": r["sources"],
                "v23": r["indices"],
                "required": len(HORIZONS) * changed.sum(),
                "hybrid": int(changed.any() and ok[0, :, changed].all()),
                "physical": int(changed.any() and ok[1, :, changed].all()),
                "qualified": ok.all(0)[:, changed].sum(),
                "blocked_by": " ".join(
                    f"{label}-{AXES[j]}-{HORIZONS[i]}"
                    for label, check in zip(("hybrid", "physical"), ok, strict=True)
                    for i, j in zip(*np.where(~check & changed), strict=True)
                ),
                "v24": r["indices"] if accept else "0 0 0",
                "accepted": int(accept),
                "hybrid_test": int(test[0, :, changed].all()) if changed.any() else "",
                "forecast_test": int(test[:, :, changed].all())
                if changed.any()
                else "",
                "v23_simulation": r["passed"],
            }
        )
    return decisions, detailed, regime_rows


if __name__ == "__main__":
    for name, rows in zip(
        ("forecast_gate", "forecast", "regime_forecast"), study(), strict=True
    ):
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
