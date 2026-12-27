"""V33. Joint PID and filter experiments on ordinary Blackbox windows."""

import csv
from contextlib import closing
from itertools import product

import numpy as np
from loop_margins import Continuous, margins
from lpv import close, grid, models, ratios
from multiband import Experiment, axis_options, summarize
from regimes import train
from study_instrumental import compare
from study_multiband import profile
from study_multiflight import references
from study_quad import AXES, ROOT, load
from wideband import Filters, Noise, adjusted, dterm_check, support

from pid_tune.importer import Library

FILES = (
    "wideband_support",
    "wideband_filters",
    "wideband_search",
    "wideband_validation",
    "wideband_changes",
)


def diagnostics(f, b, test, bank, filters):
    hz, h, c, skill, repeat, trusted, residual = support(
        f, b, test, bank.signs, filters
    )
    deviation, valid = dterm_check(f, test, hz, filters.d)
    rows = []
    for j, axis in enumerate(AXES):
        for low, high in ((5, 60), (60, 100), (100, 200), (200, 300)):
            mask = (hz >= low if low == 5 else hz > low) & (hz <= high)
            if not mask.any():
                continue
            z = deviation[j, mask & valid[j]]
            rows.append(
                {
                    "flight": f.name,
                    "axis": axis,
                    "from_hz": low,
                    "to_hz": high,
                    "bins": mask.sum(),
                    "d_bins": len(z),
                    "d_abs_db": np.median(abs(20 * np.log10(abs(z)))) if len(z) else "",
                    "d_abs_deg": np.median(abs(np.angle(z, deg=True)))
                    if len(z)
                    else "",
                    "repeat": repeat[j, mask].sum(),
                    "supported": trusted[j, mask].sum(),
                    "coherence": np.median(c[j, mask]),
                    "pilot_skill": np.median(skill[j, mask]),
                    "h1_db": np.median(20 * np.log10(abs(h[j, mask]))),
                    "residual_db": np.median(20 * np.log10(abs(residual[j, mask]))),
                    "phase_deg": np.angle(h[j, mask].mean(), deg=True),
                    "residual_phase_deg": np.angle(residual[j, mask].mean(), deg=True),
                }
            )
    stages = []
    for stage in (filters.gyro, filters.d):
        freq = np.array([20.0, 60.0, 100.0, 200.0, 300.0])
        response = stage.transfer(freq)
        for a, z in zip(freq, response, strict=True):
            stages.append(
                {
                    "flight": f.name,
                    "stage": stage.key,
                    "kind": stage.kind,
                    "rate": stage.rate,
                    "cutoff": stage.cutoff,
                    "hz": a,
                    "db": 20 * np.log10(abs(z)),
                    "phase_deg": np.angle(z, deg=True),
                    "phase_delay_ms": -1000 * np.angle(z) / (2 * np.pi * a),
                }
            )
    return rows, stages


def margin_change(before, after):
    result = {}
    for k in ("gain_db", "phase_deg", "delay_ms"):
        differences = [
            b[k] - a[k]
            for a, b in zip(before, after, strict=True)
            if a[k] != "" and b[k] != ""
        ]
        result[k] = min(differences, default="")
    result["lost"] = int(
        any(
            b[k + "_points"] < a[k + "_points"]
            for a, b in zip(before, after, strict=True)
            for k in ("phase_deg", "gain_db")
        )
    )
    return result


def trials(f, b, bank, current, check=None):
    pid = f.pid
    noise = Noise(f, b, bank.signs)
    n = 2 if check is None else 10
    base = Experiment(bank, pid, pid, n)
    before = list(margins(bank, pid, pid))
    continuous = Continuous(bank, pid, pid)
    for new in current.grid() if check is None else [check[0]]:
        model = adjusted(bank, current, new)
        exp = Experiment(model, pid, pid, n)
        exp.base = base.base
        if check is None:
            candidates = [pid, *grid(pid)]
            options = []
            for j in (0, 1):
                ranked = axis_options([exp], pid, j)[1]
                # Include noise-compatible alternatives even when the best
                # tracking options increase the high-band command energy.
                shortlist = ranked[:3]
                for item in ranked[3:]:
                    single = pid.copy()
                    single[j] = item[1]
                    if noise.change(single, current, new)[j] <= 1e-8:
                        shortlist.append(item)
                        if len(shortlist) == 6:
                            break
                options.append(shortlist)
            candidates.extend(
                np.array([r, p, pid[2]]) for (_, r), (_, p) in product(*options)
            )
        else:
            candidates = [check[1]]
        seen = set()
        for target in candidates:
            key = profile(target)
            if key in seen:
                continue
            seen.add(key)
            score = summarize([exp.evaluate(target)])
            change = noise.change(target, current, new)
            row = {
                "flight": f.name,
                "pid": key,
                "gyro_hz": new.gyro.cutoff,
                "d_hz": new.d.cutoff,
                **score,
                "noise": change.max(),
                "noise_mean": change.mean(),
            }
            delta = {"gain_db": "", "phase_deg": "", "delay_ms": "", "lost": ""}
            if score["passes"] or check is not None:
                delta = margin_change(before, list(margins(model, pid, target)))
            ok = (
                score["passes"]
                and change.max() <= 1e-8
                and not delta["lost"]
                and all(
                    delta[k] != "" and delta[k] >= threshold
                    for k, threshold in (
                        ("gain_db", -0.5),
                        ("phase_deg", -2),
                        ("delay_ms", -0.2),
                    )
                )
            )
            refine = bool(ok or check is not None)
            if refine:
                refined = Continuous(model, pid, pid, baseline=continuous)
                results = summarize([refined.evaluate(target, screen=False)])
                row.update(results)
                ok = ok and results["passes"]
            yield (
                new,
                target,
                {**row, **delta, "refined": int(refine), "eligible": int(ok)},
            )


def freeze(flights, filters):
    plans = []
    names = [n for n in flights if "flipmini" in n]
    for name in names:
        f = flights[name]
        other = next(n for n in names if n != name)
        target = flights[other].pid
        m = train(f, f.b)
        curves = {}
        for label, new in (("pid", filters[name]), ("joint", filters[other])):
            updated = adjusted(m, filters[name], new)
            curves[label] = tuple(
                close(*next(models(bank, m.x))[1], ratio)[0].mean(0)
                for bank, ratio in (
                    (m, np.ones((3, 3))),
                    (updated, ratios(f.pid, target)),
                )
            )
        plans.append((name, other, f.pid, target, m.hz, curves))
    return plans


def study():
    flights = {f.name: f for f in load(battery=True)}
    with closing(Library(ROOT / "build/closed-loop")) as library:
        sessions = {
            n: library.import_file(ROOT / "data/blackbox/chirp" / n)["sessions"][0]
            for n in flights
        }
    filters = {n: Filters.read(session) for n, session in sessions.items()}
    coverage, stages, search, validation = [], [], [], []
    for name, f in flights.items():
        b = f.b[:, f.groups % 5 < 3]
        test = f.b[:, f.groups % 5 >= 3]
        m = train(f, b)
        current = filters[name]
        rows, details = diagnostics(f, b, test, m, current)
        coverage.extend(rows)
        stages.extend(details)
        choices = list(trials(f, b, m, current))
        winner = max(
            (r for r in choices if r[2]["eligible"]),
            key=lambda r: (r[2]["worst"], -r[2]["noise"]),
            default=None,
        )
        for choice in choices:
            search.append({**choice[2], "selected": int(choice is winner)})
        if winner:
            validation.append(
                next(trials(f, test, train(f, test), current, winner[:2]))[2]
            )
    plans = freeze(flights, filters)
    refs = references({n: s for n, s in sessions.items() if "flipmini" in n})
    return coverage, stages, search, validation, list(compare(plans, refs))


if __name__ == "__main__":
    for name, rows in zip(FILES, study(), strict=True):
        if name == "wideband_search":
            study_fields = list(rows[0])
        with (ROOT / "build" / f"{name}.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(
                stream,
                fieldnames=list(rows[0])
                if rows
                else [k for k in study_fields if k != "selected"],
                lineterminator="\n",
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
