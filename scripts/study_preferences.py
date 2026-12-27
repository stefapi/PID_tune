"""V18. Freeze profile choices and confidence before CHIRP validation."""

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from multiflight import compatible
from preferences import (
    Example,
    calibrate,
    preferences,
    select,
    source,
    step_scores,
    test_evidence,
)
from study_fusion import freeze
from study_multiflight import load, references
from uncertainty import learn


@dataclass
class Decision:
    flight: object
    sources: list
    mode: str
    rows: list


def decide(flight, sources, mode, reason="", missing=()):
    p = flight.profile
    names = [s.name for s in sources]
    if (
        mode == "transfer"
        and not reason
        and (len(names) < 2 or p.name in names or len(set(names)) != len(names))
    ):
        raise ValueError("need independent sources")
    activity = float(np.mean([s.activity for s in sources])) if sources else 0.0
    rows = []
    for name, w in preferences(activity).items():
        evidence = [s.evidence for s in sources]
        j, n = select(evidence, w) if sources else (0, 0)
        row = {
            "target": p.name,
            "axis": p.axis,
            "mode": mode,
            "sources": " ".join(names or missing),
            "preference": name,
            "activity": activity if sources else None,
            "eligible": n,
            "candidate": j,
            "reason": reason or ("" if j else "no compromise"),
        }
        if j:
            row["margin"] = min(e.floor(w)[j] for e in evidence)
        rows.append(row)
    return Decision(flight, sources, mode, rows)


def prepare(plans):
    decisions = []
    for plan in plans:
        f = plan.flight
        try:
            local = source(plan)
        except ValueError as exc:
            decisions.append(decide(f, [], "local", str(exc)))
        else:
            decisions.append(decide(f, [local], "local"))
        pool = [other for other in plans if compatible(other.flight.profile, f.profile)]
        if len(pool) < 2:
            continue
        try:
            sources = [source(other, f.profile) for other in pool]
        except ValueError as exc:
            decision = decide(
                f,
                [],
                "transfer",
                str(exc),
                [other.flight.profile.name for other in pool],
            )
        else:
            decision = decide(f, sources, "transfer")
        decisions.append(decision)
    return decisions


def crosscheck(decision):
    """Assess each fixed candidate on other donors, excluding the target entirely."""
    ids = sorted({0, *[r["candidate"] for r in decision.rows]})
    if len(ids) == 1:
        return
    by_donor = []
    for donor in decision.sources:
        r = donor.plan.record
        b = r.blocks[:, r.active()]
        by_donor.append(
            [
                test_evidence(src, b, ids, seed=(11, 13))
                for src in decision.sources
                if src.name != donor.name
            ]
        )
    for row in decision.rows:
        if row["candidate"]:
            j = ids.index(row["candidate"])
            w = preferences(row["activity"])[row["preference"]]
            votes = sum(all(t.qualifies(w)[j] for t in group) for group in by_donor)
            row.update(
                cross_votes=votes,
                cross_confidence=(1 + votes) / (2 + len(by_donor)),
                unanimous=int(votes == len(by_donor)),
            )


def evaluate(decision, ref=None, session=None):
    f = decision.flight
    old = (
        decision.sources[0].plan.choices["v17"]
        if decision.mode == "local" and decision.sources and ref is not None
        else 0
    )
    ids = sorted({0, old, *[r["candidate"] for r in decision.rows]})
    if len(ids) == 1:
        return
    active = f.blocks[0].std(1) >= 5
    if decision.mode == "local":
        active &= f.groups % 5 == 4
    b = f.blocks[:, active]
    target_steps = None
    if decision.mode == "transfer":
        # Independent step response estimate only after freezing all decisions.
        fit = learn(f.blocks, f.groups, session, f.profile.axis)
        target_steps = step_scores(
            [fit.baseline.model, fit.weighted.model], decision.sources[0].scales[ids]
        )
    tests = [
        test_evidence(s, b, ids, ref, target_steps=target_steps)
        for s in decision.sources
    ]
    key = "test" if ref is not None else "free"
    for r in decision.rows:
        if old:
            w = preferences(r["activity"])[r["preference"]]
            r.update(
                v17_candidate=old, v17_pass=int(tests[0].qualifies(w)[ids.index(old)])
            )
        if not r["candidate"]:
            continue
        j = ids.index(r["candidate"])
        w = preferences(r["activity"])[r["preference"]]
        r[key + "_score"] = min(t.floor(w)[j] for t in tests)
        r[key + "_pass"] = int(all(t.qualifies(w)[j] for t in tests))
        if ref is not None:
            v = np.minimum.reduce([t.values[j].min(0) for t in tests])
            replay = [t.replay_scores for t in tests]
            r.update(
                clip_pp=max(100 * np.max(s.clip[:, j] - s.clip[:, 0]) for s in replay),
                tracking=min(s.gains()[:, j].min() for s in replay),
                effort_pct=max(
                    100 * np.max(s.effort[:, j] / s.effort[:, 0] - 1) for s in replay
                ),
                test_safe=int(all(t.safe[j] for t in tests)),
                **dict(
                    zip(
                        ("band", "pilot", "residual", "rise", "peak", "tail"),
                        v,
                        strict=True,
                    )
                ),
            )


def study(free_only=False):
    flights, sessions = load()
    plans = [freeze(f, sessions[f.profile.name], []) for f in flights]
    decisions = prepare(plans)
    examples = []
    for d in decisions:
        if d.mode == "transfer":
            crosscheck(d)
        if d.mode == "local":
            evaluate(d)
            examples.extend(
                Example(r["target"], r["preference"], r["margin"], bool(r["free_pass"]))
                for r in d.rows
                if r["candidate"]
            )
    for d in decisions:
        for r in d.rows:
            if r["candidate"]:
                probability, baseline, count = calibrate(
                    examples, r["target"], r["preference"], r["margin"]
                )
                r.update(
                    confidence=probability, pooled=baseline, calibration_flights=count
                )
    if not free_only:
        refs = references(sessions)
        for d in decisions:
            p = d.flight.profile
            if (p.name, p.axis) in refs:
                evaluate(d, refs[p.name, p.axis], sessions[p.name])
    return [r for d in decisions for r in d.rows]


def write(path, free_only=False):
    rows = study(free_only)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=list(dict.fromkeys(k for row in rows for k in row)),
            lineterminator="\n",
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    k: (round(float(v), 6) if np.isfinite(v) else "")
                    if isinstance(v, (float, np.floating))
                    else v
                    for k, v in row.items()
                }
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--free-only", action="store_true")
    folder = Path(__file__).resolve().parents[1] / "build"
    folder.mkdir(exist_ok=True)
    write(folder / "preferences.csv", parser.parse_args().free_only)
