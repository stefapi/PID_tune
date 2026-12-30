"""V20. Fit on clean windows, evaluate nonlinear replay including motor contacts."""

import csv
from dataclasses import replace

import numpy as np
from differential import spectra
from fusion import anchored
from motor_reserve import assess_mixer
from preferences import package, preferences, step_scores
from study_closed_loop import ROOT
from study_coupled import mixer
from study_fusion import freeze
from study_multiflight import load, references
from study_preferences import prepare
from uncertainty import learn
from windup import Controller, Replay, choose

KEYS = ("v19", "uncosted", "v20")


def ki(profile):
    return 0.244381 * profile.pid[1] * (2.5 if profile.axis == "yaw" else 1)


def replay(src, f, ids, test, target):
    p = f.profile
    b = f.blocks
    active = b[0].std(1) >= 5
    if not (test and target.name != src.name):
        active &= f.groups % 5 == (4 if test else 3)
    b = b[:, active]
    source = src.plan.flight
    signs = mixer(source.blocks[:, source.groups % 5 < 3])
    ctrl = Controller.read(ROOT / "data/blackbox/chirp" / p.name, p.axis)
    controller = Replay(ctrl, b, p.rate, signs)
    report = assess_mixer(
        [replace(m, pid=(m.pid[0], ki(target), m.pid[2])) for m in src.bodies],
        b,
        f.groups[active],
        src.scales[ids],
        np.expm1(src.plan.record.fit.predict(b)),
        (17, 23, 31, 43) if test else 7,
        config=ctrl.config,
        controller=controller,
    )
    return report


def safe(report):
    # Price clipping by its tracking consequence, retain pole and effort limits.
    scores = report.scores
    return replace(scores, clip=np.zeros_like(scores.clip)).admissible().all(0) & (
        scores.gains().min(0) >= -2
    )


def key(f):
    return f.profile.name, f.profile.axis


def select(d, events):
    evidence = [
        replace(s.evidence, safe=np.ones(len(s.scales), bool)) for s in d.sources
    ]
    weights = preferences(d.rows[0]["activity"])
    ok = np.logical_or.reduce(
        [
            np.logical_and.reduce([e.qualifies(w) for e in evidence])
            for w in weights.values()
        ]
    )
    ok[0] = True
    ids = np.flatnonzero(ok)
    reports = [
        replay(s, events[key(s.plan.flight)], ids, False, d.flight.profile)
        for s in d.sources
    ]
    checks = [
        replace(e, values=e.values[ids], safe=safe(r))
        for e, r in zip(evidence, reports, strict=True)
    ]
    cost = np.maximum.reduce([r.metrics["cost"] for r in reports])
    for row in d.rows:
        w = weights[row["preference"]]
        row["uncosted"] = int(ids[choose(checks, w, 0)])
        j = choose(checks, w, cost)
        row["v20"] = int(ids[j])
        row["selection_cost"] = cost[j]


def audit(d, event, ref, session):
    ids = sorted({0, *[r[k] for r in d.rows for k in KEYS]})
    if len(ids) == 1:
        return
    f = d.flight
    transfer = d.mode == "transfer"
    active = f.blocks[0].std(1) >= 5
    if not transfer:
        active &= f.groups % 5 == 4
    hz, fft = spectra(f.blocks[:, active], f.profile.rate)
    if not np.allclose(hz, ref[0]):
        raise ValueError("frequency grid")
    if transfer:
        fit = learn(f.blocks, f.groups, session, f.profile.axis)
        steps = step_scores(
            [fit.baseline.model, fit.weighted.model], d.sources[0].scales[ids]
        )
    checks = []
    reports = []
    for src in d.sources:
        report = replay(src, event, ids, True, f.profile)
        reports.append(report)
        gains = np.array(
            [[anchored(src.models[0], ref[1], fft, s)] for s in src.scales[ids]]
        )
        checks.append(
            package(gains, safe(report), steps if transfer else src.steps[ids])
        )
    cost = np.maximum.reduce([r.metrics["cost"] for r in reports])
    for row in d.rows:
        w = preferences(row["activity"])[row["preference"]]
        for k in KEYS:
            j = ids.index(row[k])
            if j:
                row[k + "_cost"] = cost[j]
                row[k + "_pass"] = int(
                    all(
                        e.qualifies(w)[j] and e.floor(w)[j] - cost[j] >= 0.1
                        for e in checks
                    )
                )
                row[k + "_impact"] = max(r.metrics["impact_rms"][j] for r in reports)
                row[k + "_tracking"] = min(
                    r.scores.gains()[:, j].min() for r in reports
                )


def integral_rmse(b, change, tail, step, ctrl):
    # Measured starting I, rolling 20 ms increments, no fitting on the test data.
    total = np.cumsum(change, axis=1)[:, tail]
    actual = b[3, :, tail]
    predicted = np.clip(
        actual[:, :-step] + total[:, step:] - total[:, :-step],
        -ctrl.i_limit,
        ctrl.i_limit,
    )
    return np.sqrt(np.mean((predicted - actual[:, step:]) ** 2))


def inventory(f, clean):
    p = f.profile
    ctrl = Controller.read(ROOT / "data/blackbox/chirp" / p.name, p.axis)
    signs = mixer(clean.blocks[:, clean.groups % 5 < 3])
    for role, mask in (
        ("selection", f.groups % 5 == 3),
        ("test", f.groups % 5 == 4),
        ("all", np.ones(len(f.groups), bool)),
    ):
        b = f.blocks[:, mask & (f.blocks[0].std(1) >= 5)]
        state = Replay(ctrl, b, p.rate, signs)
        tail = slice(round(0.1 * p.rate), None)
        motors = b[6:10, :, tail]
        contact = (motors.min(0) <= 0) | (motors.max(0) >= 100)
        step = round(0.02 * p.rate)
        change = (b[0] - b[1]) * ki(p) / p.rate

        yield {
            "i_rmse_plain": integral_rmse(b, change, tail, step, ctrl),
            "i_rmse_relax": integral_rmse(b, change * state.relax, tail, step, ctrl),
            "target": p.name,
            "axis": p.axis,
            "role": role,
            "windows": len(contact),
            "samples": contact.size,
            "contacts": contact.sum(),
            "full": (np.ptp(motors, axis=0) >= 99.9).sum(),
            "demand": (np.ptp(state.raw[..., tail], axis=0) > 100).sum(),
            "idle_peak_pct": 100 * state.idle[:, tail].max(),
            "relax_mean": state.relax[:, tail].mean(),
            "i_peak_pct": 100 * abs(b[3, :, tail]).max() / ctrl.i_limit,
        }


def study():
    flights, sessions = load()
    events = {key(f): f for f in load(contacts=True)[0]}
    plans = [freeze(f, sessions[f.profile.name], []) for f in flights]
    decisions = prepare(plans)
    with (ROOT / "data/reference/reserve.csv").open() as stream:
        old = {
            (r["target"], r["axis"], r["mode"], r["preference"]): int(r["v19"])
            for r in csv.DictReader(stream)
        }
    for d in decisions:
        for row in d.rows:
            row["v19"] = old[*key(d.flight), d.mode, row["preference"]]
            for k in ("candidate", "margin", "eligible"):
                row.pop(k, None)
            if d.sources:
                row.pop("reason")
            row.update(uncosted=0, v20=0)
        if d.sources:
            select(d, events)
    refs = references(sessions)
    for d in decisions:
        if d.sources and key(d.flight) in refs:
            audit(
                d,
                events[key(d.flight)],
                refs[key(d.flight)],
                sessions[d.flight.profile.name],
            )
    return [r for d in decisions for r in d.rows], [
        r for f in flights for r in inventory(events[key(f)], f)
    ]


def write(folder):
    for name, rows in zip(("windup", "contacts"), study(), strict=True):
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
    folder = ROOT / "build"
    folder.mkdir(exist_ok=True)
    write(folder)
