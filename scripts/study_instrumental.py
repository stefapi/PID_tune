"""V26. Blind PID profile changes, MIMO identification and causal forecasts."""

import csv
from contextlib import closing

import numpy as np
from forecast import HORIZONS
from hybrid import improvement
from instrumental import METHODS, controller, identify, injection, transfer, transforms
from observer import Hybrid, labels, origins, project
from study_closed_loop import AOS
from study_forecast import qualify
from study_multiflight import references
from study_physical import read
from study_quad import AXES, ROOT, load

from pid_tune.analysis import chirp
from pid_tune.analysis.explorer import Traces
from pid_tune.importer import Library


def predict_profiles(f, target_pid, models):
    # No target traces, sweep frequencies or validity masks are available here.
    hz = np.fft.rfftfreq(f.b.shape[-1], 1 / f.rate)
    hz = hz[(hz >= 5) & (hz <= 60)]
    coeff = controller(f, f.b, hz, models["direct"].plant.signs)
    if np.any(f.pid <= 0) or np.any(target_pid <= 0):
        raise ValueError("inactive profile gain")
    return hz, {
        method: tuple(
            injection(m.plant, hz, coeff, ratio)
            for ratio in (np.ones((3, 3)), target_pid / f.pid)
        )
        for method, m in models.items()
    }


def freeze(flights):
    plans = []
    for source in AOS:
        f = flights[source]
        models = identify(f.b, f.rate)
        for target in AOS:
            if source == target:
                continue
            pid = flights[target].pid
            hz, curves = predict_profiles(f, pid, models)
            plans.append((source, target, f.pid, pid, hz, curves))
    return plans


def compare(plans, refs):
    for source, target, base_pid, pid, hz, curves in plans:
        for j, axis in enumerate(AXES):
            f, h = refs[source, axis]
            g, t = refs[target, axis]
            if not np.allclose(f, hz) or not np.allclose(g, hz, rtol=0.0002):
                raise ValueError("CHIRP grid")
            mask = np.isfinite(h) & np.isfinite(t)
            observed = t[mask] - h[mask]
            for method, (start, end) in curves.items():
                a = start[mask, j, j]
                b = end[mask, j, j]
                delta = b - a
                yield {
                    "source": source,
                    "target": target,
                    "axis": axis,
                    "method": method,
                    "source_pid": " ".join(map(str, base_pid[j])),
                    "target_pid": " ".join(map(str, pid[j])),
                    "changed": int(np.any(base_pid[j] != pid[j])),
                    "bins": mask.sum(),
                    "predicted_band": improvement(a, delta),
                    "observed_band": improvement(h[mask], observed),
                    "delta_error": 100
                    * np.linalg.norm(observed - delta)
                    / np.linalg.norm(observed),
                    "target_error": 100
                    * np.linalg.norm(b - t[mask])
                    / np.linalg.norm(t[mask]),
                    "measured_delta_rms": np.sqrt(np.mean(abs(observed) ** 2)),
                    "predicted_delta_rms": np.sqrt(np.mean(abs(delta) ** 2)),
                }


def sweep_matrices(session, hz):
    """Fit each reserved repetition separately, controlling for other stick inputs."""
    cache = ROOT / "build/closed-loop"
    sweeps = chirp.analyze_session(cache, session)
    by_axis = [[q for q in sweeps if q.axis == axis and not q.reason] for axis in AXES]
    if any(len(q) != 2 for q in by_axis):
        raise ValueError("two sweeps per axis required")
    names = [f"{name}[{j}]" for name in ("setpoint", "gyroADC") for j in range(3)]
    data = Traces(cache / session["arrow"], session, names)
    matrices = []
    for group in zip(*by_axis, strict=True):
        n = group[0].size
        starts = np.concatenate([q.starts for q in group])
        indices = starts[:, None] + np.arange(n)
        bins = np.rint(hz * n / session["measured_hz"]).astype(int)
        fft = np.stack(
            [
                np.fft.rfft(data.values[name][indices] * np.hanning(n))[:, bins]
                for name in names
            ]
        )
        x, y = np.split(fft.transpose(2, 1, 0), 2, axis=-1)
        if np.any(np.linalg.cond(x) > 100):
            raise ValueError("weak excitation in sweep")
        matrices.append((np.linalg.pinv(x) @ y).transpose(0, 2, 1))
    return matrices


def cross_check(plans, sessions, refs):
    seen = set()
    for source, _, _, _, hz, curves in plans:
        if source in seen:
            continue
        seen.add(source)
        first, second = sweep_matrices(sessions[source], hz)
        mask = np.logical_and.reduce(
            [np.isfinite(refs[source, axis][1]) for axis in AXES]
        )
        for i, axis in enumerate(AXES):
            for j, other in enumerate(AXES):
                if i == j:
                    continue
                a, b = first[mask, i, j], second[mask, i, j]
                mean = (a + b) / 2
                norm = np.linalg.norm(mean)
                yield {
                    "flight": source,
                    "input": other,
                    "output": axis,
                    "bins": mask.sum(),
                    "response_rms": norm / np.sqrt(mask.sum()),
                    "repeat_difference_pct": 100 * np.linalg.norm(a - b) / norm,
                    **{
                        method: 100 * np.linalg.norm(pair[0][mask, i, j] - mean) / norm
                        for method, pair in curves.items()
                    },
                }


def diagnostics(f, models):
    b = f.b[:, f.groups % 5 == 4]
    motor = project(models["direct"].plant.signs, b[6:10])
    hz, u, y, _ = transforms(motor, b[21:24], b[14:17], f.rate)
    for method, m in models.items():
        pred = transfer(m.plant, hz)
        error = y - pred @ u
        for j, axis in enumerate(AXES):
            coupling = m.plant.coupling if m.plant.coupling is not None else np.eye(3)
            yield {
                "flight": f.name,
                "method": method,
                "axis": axis,
                "median_strength": np.median(m.strength[:, j]),
                "strong_bins": np.sum(m.strength[:, j] >= 0.2),
                "bins": len(hz),
                "median_smin": np.median(m.smallest),
                "tau_ms": -1000 / f.rate / np.log(m.plant.pole[j]),
                "delay_ms": 1000 * m.plant.delay[j] / f.rate,
                **{"from_" + name: coupling[j, i] for i, name in enumerate(AXES)},
                "accel_error": 100
                * np.linalg.norm(error[:, j])
                / np.linalg.norm(y[:, j]),
            }


def audit(source, f, models, role, mask, rows, baseline):
    b = f.b[:, mask]
    k = origins(b, f.rate)
    target = labels(b, k, f.rate)
    groups = np.repeat(f.groups[mask], len(k))
    gates = {}
    for method, m in models.items():
        run = m.forecast(f, b, k)
        errors = (
            np.stack((np.zeros_like(target), run.nominal, run.hybrid)) - target
        ) ** 2
        rms, _, hybrid = qualify(errors, groups)
        _, _, physical = qualify(errors[:2], groups)
        gates[method] = np.stack((physical, hybrid))
        for i, ms in enumerate(HORIZONS):
            for j, axis in enumerate(AXES):
                if method == "direct":
                    old = baseline[source, f.name, role, ms, axis]
                    if not np.allclose(
                        rms[:, i, j],
                        [float(old[key]) for key in ("hold", "kalman", "hybrid")],
                        rtol=0,
                        atol=1e-7,
                    ):
                        raise ValueError("V25 control mismatch")
                rows.append(
                    {
                        "source": source,
                        "flight": f.name,
                        "role": role,
                        "method": method,
                        "ms": ms,
                        "axis": axis,
                        "hold": rms[0, i, j],
                        "kalman": rms[1, i, j],
                        "hybrid": rms[2, i, j],
                        "kalman_pass": int(physical[i, j]),
                        "hybrid_pass": int(hybrid[i, j]),
                    }
                )
    return gates


def study():
    flights = {f.name: f for f in load(battery=True)}
    plans = freeze(flights)
    detailed = []
    diagnostics_rows = []
    models = {}
    baseline = {
        (r["source"], r["flight"], r["role"], int(r["ms"]), r["axis"]): r
        for r in read("observer")
    }
    selection = {}
    for n, f in flights.items():
        b = f.b[:, f.groups % 5 < 3]
        estimates = identify(b, f.rate)
        models[n] = {k: Hybrid.calibrate(f, b, v.plant) for k, v in estimates.items()}
        selection[n] = audit(
            n, f, models[n], "selection", f.groups % 5 == 3, detailed, baseline
        )
        diagnostics_rows.extend(diagnostics(f, estimates))
    decisions = []
    for r in read("observer_gate"):
        f = flights[r["flight"]]
        sources = r["sources"].split()
        mode = r["mode"]
        if mode == "transfer" and (f.name in sources or len(set(sources)) != 2):
            raise ValueError("target leakage")
        changed = np.array(list(map(int, r["candidate"].split()))) != 0
        mask = f.groups % 5 == 4 if mode == "local" else np.ones(len(f.groups), bool)
        tests = [
            audit(n, f, models[n], mode, mask, detailed, baseline) for n in sources
        ]
        for method in METHODS:
            ok = np.logical_and.reduce([selection[n][method] for n in sources])
            check = np.logical_and.reduce([t[method] for t in tests])
            decisions.append(
                {
                    "flight": f.name,
                    "mode": mode,
                    "sources": r["sources"],
                    "method": method,
                    "candidate": r["candidate"],
                    "required": 4 * changed.sum(),
                    "qualified": ok.all(0)[:, changed].sum(),
                    "accepted": int(changed.any() and ok[:, :, changed].all()),
                    "forecast_test": int(check[:, :, changed].all()),
                }
            )
    with closing(Library(ROOT / "build/closed-loop")) as library:
        sessions = {
            n: library.import_file(ROOT / "data/blackbox/chirp" / n)["sessions"][0]
            for n in AOS
        }
    refs = references(sessions)
    return (
        decisions,
        detailed,
        diagnostics_rows,
        list(compare(plans, refs)),
        list(cross_check(plans, sessions, refs)),
    )


if __name__ == "__main__":
    for name, rows in zip(
        (
            "instrumental_gate",
            "instrumental",
            "coupling",
            "counterfactual",
            "cross_axis",
        ),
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
