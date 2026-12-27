"""V25. Causal forecasts, held-out frequency response and PID sensitivity audit."""

import csv

import numpy as np
from forecast import HORIZONS
from observer import Hybrid, labels, origins, project, spectrum
from study_forecast import qualify
from study_physical import read
from study_quad import AXES, ROOT, load

METHODS = ("hold", "spectral", "kalman", "hybrid")


def response(f, m, fit):
    hz, obs, coh, pred = fit
    p = m.plant
    b = f.b[:, f.groups % 5 == 4]
    _, test, quality, _ = spectrum(project(p.signs, b[6:10]), b[21:24], f.rate)
    for j, axis in enumerate(AXES):
        for i, freq in enumerate(hz):
            yield {
                "flight": f.name,
                "axis": axis,
                "hz": freq,
                "train_gain": abs(obs[j, i]),
                "train_phase": np.angle(obs[j, i], deg=True),
                "train_coherence": coh[j, i],
                "model_gain": abs(pred[j, i]),
                "model_phase": np.angle(pred[j, i], deg=True),
                "test_gain": abs(test[j, i]),
                "test_phase": np.angle(test[j, i], deg=True),
                "test_coherence": quality[j, i],
                "tau_ms": -1000 / f.rate / np.log(p.pole[j]),
                "delay_ms": 1000 * p.delay[j] / f.rate,
                "lead_ms": 1000 * p.lead[j],
                "kalman_speed": p.K[j, 0],
                "kalman_motor": p.K[j, 1],
                "kalman_disturbance": p.K[j, 2],
            }


def sensitivity(f, forecast):
    # +/- one integer step on each active gain in isolation. Keep initial state fixed.
    for j, axis in enumerate(AXES):
        for a, term in enumerate("PID"):
            if not f.pid[j, a]:
                continue
            varied = []
            for step in (-1, 1):
                pid = f.pid.copy()
                pid[j, a] += step
                varied.append(forecast.variant(pid))
            delta = (varied[1][0] - varied[0][0]) / 2
            corrected = (varied[1][1] - varied[0][1]) / 2
            if not np.allclose(delta, corrected, atol=1e-10, rtol=1e-10):
                raise ValueError("residual altered PID sensitivity")
            for h, ms in enumerate(HORIZONS):
                yield {
                    "flight": f.name,
                    "axis": axis,
                    "term": term,
                    "ms": ms,
                    "rms_per_unit": np.sqrt(np.mean(delta[h, j] ** 2)),
                    "max_difference": np.max(abs(delta[h] - corrected[h])),
                }


def evaluate(f, m, mask, role):
    b = f.b[:, mask]
    k = origins(b, f.rate)
    forecast = m.forecast(f, b, k)
    target = labels(b, k, f.rate)
    error = (
        np.stack(
            (
                np.zeros_like(target),
                forecast.spectral,
                forecast.nominal,
                forecast.hybrid,
            )
        )
        - target
    ) ** 2
    groups = np.repeat(f.groups[mask], len(k))
    rms, wins, hybrid = qualify(error, groups)
    _, kw, physical = qualify(error[:3], groups)
    _, sw, spectral = qualify(error[:2], groups)
    rows = []
    for i, ms in enumerate(HORIZONS):
        for j, axis in enumerate(AXES):
            rows.append(
                {
                    "ms": ms,
                    "axis": axis,
                    "origins": len(groups),
                    "groups": len(np.unique(groups)),
                    **{name: rms[l, i, j] for l, name in enumerate(METHODS)},
                    "spectral_wins": sw[i, j],
                    "kalman_wins": kw[i, j],
                    "hybrid_wins": wins[i, j],
                    "spectral_pass": int(spectral[i, j]),
                    "kalman_pass": int(physical[i, j]),
                    "hybrid_pass": int(hybrid[i, j]),
                }
            )
    checks = list(sensitivity(f, forecast)) if role == "local" else []
    return rows, checks, np.stack((hybrid, physical))


def study():
    flights = {f.name: f for f in load(battery=True)}
    models = {n: Hybrid.fit(f) for n, f in flights.items()}
    detailed = []
    checks = []
    baseline = {
        (r["source"], r["flight"], r["role"], int(r["ms"]), r["axis"]): r
        for r in read("forecast")
    }

    def audit(source, f, role, mask):
        rows, sensitivity_rows, passed = evaluate(f, models[source][0], mask, role)
        checks.extend(sensitivity_rows)
        for row in rows:
            old = baseline[source, f.name, role, row["ms"], row["axis"]]
            if not np.isclose(
                float(old["hold"]), row["hold"], atol=1e-7, rtol=0
            ) or row["origins"] != int(old["origins"]):
                raise ValueError("V24 split mismatch")
            detailed.append(
                {
                    "source": source,
                    "flight": f.name,
                    "role": role,
                    "v24_physics": old["physics"],
                    "v24_hybrid": old["combined"],
                    **row,
                }
            )
        return passed

    selection = {
        n: audit(n, f, "selection", f.groups % 5 == 3) for n, f in flights.items()
    }
    plans = []
    for r in read("forecast_gate"):
        name, mode = r["flight"], r["mode"]
        sources = r["sources"].split()
        if mode == "transfer" and (len(set(sources)) != 2 or name in sources):
            raise ValueError("target leakage")
        changed = np.array(list(map(int, r["v23"].split()))) != 0
        ok = np.logical_and.reduce([selection[n] for n in sources])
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
                "candidate": r["v23"],
                "required": len(HORIZONS) * changed.sum(),
                "qualified": ok.all(0)[:, changed].sum(),
                "blocked_by": " ".join(
                    f"{label}-{AXES[j]}-{HORIZONS[i]}"
                    for label, check in zip(("hybrid", "kalman"), ok, strict=True)
                    for i, j in zip(*np.where(~check & changed), strict=True)
                ),
                "accepted": int(accept),
                "forecast_test": int(test[:, :, changed].all()),
                "v23_simulation": r["v23_simulation"],
            }
        )
    return (
        decisions,
        detailed,
        [r for n, f in flights.items() for r in response(f, *models[n])],
        checks,
    )


if __name__ == "__main__":
    for name, rows in zip(
        ("observer_gate", "observer", "motor_response", "pid_sensitivity"),
        study(),
        strict=True,
    ):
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
