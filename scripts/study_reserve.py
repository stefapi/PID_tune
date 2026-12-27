"""V19: freeze three selectors, then audit them under the same mixer and gestures."""

import csv
from dataclasses import replace
from pathlib import Path

import numpy as np
from differential import spectra
from fusion import anchored
from motor_reserve import Config, assess_mixer
from preferences import package, preferences, select, step_scores
from study_closed_loop import ROOT
from study_fusion import freeze
from study_multiflight import load, references
from study_preferences import prepare
from uncertainty import learn


def config(flight):
    return Config.read(
        ROOT / "data/blackbox/chirp" / flight.profile.name, flight.profile.axis
    )


def replay(src, flight, mask, ids, seed):
    b = flight.blocks[:, mask]
    return assess_mixer(
        src.bodies,
        b,
        flight.groups[mask],
        src.scales[ids],
        np.expm1(src.plan.record.fit.predict(b)),
        seed,
        config=config(flight),
    )


def select_variants(d):
    if not d.sources:
        return
    # Screen only on the six objective limits. Recompute all mixer constraints.
    evidence = [
        replace(s.evidence, safe=np.ones(len(s.scales), bool)) for s in d.sources
    ]
    ok = np.zeros(len(d.sources[0].scales), bool)
    for row in d.rows:
        w = preferences(row["activity"])[row["preference"]]
        ok |= np.logical_and.reduce([e.qualifies(w) for e in evidence])
    ok[0] = True
    ids = np.flatnonzero(ok)
    reports = []
    for src in d.sources:
        f = src.plan.flight
        mask = src.plan.record.active() & (f.groups % 5 == 3)
        reports.append(replay(src, f, mask, ids, 7))
    risk = np.maximum.reduce([r.risk for r in reports])
    for key in ("mixer", "v19"):
        checks = []
        for e, r in zip(evidence, reports, strict=True):
            valid = r.admissible()
            if key == "v19":
                valid &= risk <= 0.1
            checks.append(replace(e, values=e.values[ids], safe=valid))
        for row in d.rows:
            w = preferences(row["activity"])[row["preference"]]
            j, _ = select(checks, w)
            row[key] = int(ids[j])
            if j:
                row[key + "_risk"] = risk[j]


def audit(d, ref, session):
    p = d.flight.profile
    ids = sorted(
        {0, *[r.get(k, 0) for r in d.rows for k in ("candidate", "mixer", "v19")]}
    )
    if len(ids) == 1:
        return []
    active = d.flight.blocks[0].std(1) >= 5
    if d.mode == "local":
        active &= d.flight.groups % 5 == 4
    hz, fft = spectra(d.flight.blocks[:, active], p.rate)
    if not np.allclose(hz, ref[0]):
        raise ValueError("frequency grid")
    target_steps = None
    if d.mode == "transfer":
        fit = learn(d.flight.blocks, d.flight.groups, session, p.axis)
        target_steps = step_scores(
            [fit.baseline.model, fit.weighted.model], d.sources[0].scales[ids]
        )
    reports = []
    checks = []
    for src in d.sources:
        report = replay(src, d.flight, active, ids, (17, 23, 31, 43))
        reports.append(report)
        gains = np.array(
            [[anchored(src.models[0], ref[1], fft, s)] for s in src.scales[ids]]
        )
        checks.append(
            package(
                gains,
                report.admissible(),
                src.steps[ids] if target_steps is None else target_steps,
            )
        )
    risk = np.maximum.reduce([r.risk for r in reports])
    for row in d.rows:
        w = preferences(row["activity"])[row["preference"]]
        for key in ("candidate", "mixer", "v19"):
            j = ids.index(row[key])
            if j:
                name = "v18" if key == "candidate" else key
                passed = all(t.qualifies(w)[j] for t in checks)
                row[name + "_pass"] = int(passed)
                row[name + "_reserved"] = int(passed and risk[j] <= 0.1)
    result = []
    for k, j in enumerate(ids):
        row = {
            "target": p.name,
            "axis": p.axis,
            "mode": d.mode,
            "candidate": j,
            "risk": risk[k],
            "tracking": min(r.scores.gains()[:, k].min() for r in reports),
            "effort_pct": max(
                100 * np.max(r.scores.effort[:, k] / r.scores.effort[:, 0] - 1)
                for r in reports
            ),
        }
        for name in reports[0].metrics:
            row[name] = (min if name == "span_min" else max)(
                r.metrics[name][k] for r in reports
            )
        result.append(row)
    return result


def stress_test(plans):
    for plan in plans:
        if not plan.bodies:
            continue
        f = plan.flight
        p = f.profile
        mask = f.groups % 5 == 4
        b = f.blocks[:, mask]
        # All held-out gestures including quiet ones. Fixed model and clean input.
        for factor in (1.0, 1.5, 2.0):
            r = assess_mixer(
                [plan.bodies[1]],
                b,
                f.groups[mask],
                plan.scales[:1],
                np.zeros(b.shape[1]),
                7,
                stress=factor,
                config=config(f),
            )
            yield {
                "source": p.name,
                "axis": p.axis,
                "stress": factor,
                **{k: v[0] for k, v in r.metrics.items()},
            }


def study():
    flights, sessions = load()
    plans = [freeze(f, sessions[f.profile.name], []) for f in flights]
    decisions = prepare(plans)
    for d in decisions:
        select_variants(d)
    refs = references(sessions)
    tests = []
    rows = []
    for d in decisions:
        p = d.flight.profile
        if d.sources and (p.name, p.axis) in refs:
            tests.extend(audit(d, refs[p.name, p.axis], sessions[p.name]))
        for r in d.rows:
            r["v18"] = r.pop("candidate")
            for key in ("mixer", "v19"):
                r.setdefault(key, 0)
            rows.append(r)
    return rows, tests, list(stress_test(plans))


def write(folder):
    for name, rows in zip(("reserve", "authority", "stress"), study(), strict=True):
        with (folder / f"{name}.csv").open("w", newline="") as stream:
            w = csv.DictWriter(
                stream,
                fieldnames=list(dict.fromkeys(k for row in rows for k in row)),
                lineterminator="\n",
            )
            w.writeheader()
            for row in rows:
                w.writerow(
                    {
                        k: (round(float(v), 7) if np.isfinite(v) else "")
                        if isinstance(v, (float, np.floating))
                        else v
                        for k, v in row.items()
                    }
                )


if __name__ == "__main__":
    folder = Path(__file__).resolve().parents[1] / "build"
    folder.mkdir(exist_ok=True)
    write(folder)
