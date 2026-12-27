"""V12. Cross source models with independent gestures before freezing PID choices."""

import csv
import sys
from dataclasses import replace
from itertools import permutations, product

import numpy as np
from multiflight_search import frequency_scores
from pareto import BUDGET, OBJECTIVES, representatives, search
from robust import assess, grid
from study_multiflight import load, references
from study_pareto import heldout, plans


def local_grid(pid):
    """Preserve V11 indices, then add all distinct one-unit neighbours within 10%."""
    original = grid(pid)
    seen = set(map(tuple, np.rint(original * pid).astype(int)))
    extra = []
    for delta in product((0, -1, 1), repeat=3):
        value = pid + delta
        if tuple(value) not in seen and (10 * np.abs(delta) <= pid).all():
            extra.append(value / pid)
    return np.vstack([original, *extra])


def replay_source(model, donor, scales):
    own = model.record.name == donor.record.name
    r = donor.record
    active = r.active()
    if own:
        active &= r.groups % 5 >= 3
    b = r.blocks[:, active]
    scores = assess(
        model.models,
        b,
        scales,
        np.expm1(model.record.fit.predict(b)),
        7 if own else (11, 13),
    )
    acro, band = frequency_scores(model.loops, scales, b, model.models[0].rate)
    return replace(
        model,
        scores=scores,
        temporal=scores.gains().min(0),
        spectral=acro,
        injection=band,
        admissible=scores.admissible().all(0),
    )


def guarded_choices(result):
    allowed = result.pareto & (result.values >= -BUDGET / 2).all(1)
    return representatives(result.values, allowed)


def transfer(plan):
    sources = plan.trials
    names = {t.record.name for t in sources}
    if len(names) != len(sources) or len(names) < 2 or plan.dst.profile.name in names:
        raise ValueError("need distinct independent sources")
    scales = local_grid(plan.dst.profile.pid)
    own = [replay_source(t, t, scales) for t in sources]
    fine = search(own, scales)
    crossed = [replay_source(t, d, scales) for t, d in permutations(sources, 2)]
    robust = search(own + crossed, scales)
    # Reserve half the experimental loss budget for unseen flight conditions.
    guarded = replace(robust, choices=guarded_choices(robust))
    variants = {"v11": plan.result, "fine": fine, "cross": robust, "v12": guarded}
    selected = sorted({j for v in variants.values() for j in v.choices.values() if j})
    return replace(plan, scales=scales, result=guarded), variants, selected


def study():
    flights, sessions = load()
    frozen = [transfer(plan) for plan in plans(flights, sessions)]
    refs = references(sessions)
    for plan, variants, selected in frozen:
        p = plan.dst.profile
        tests = dict(
            heldout(plan, sessions[p.name], refs[p.name, p.axis], indices=selected)
        )
        for version, result in variants.items():
            for preference, j in result.choices.items():
                yield dict(
                    target=p.name,
                    axis=p.axis,
                    version=version,
                    preference=preference,
                    candidate=j,
                    baseline_valid=int(result.feasible[0]),
                    alternatives=len(result.feasible) - 1,
                    feasible=int(result.feasible[1:].sum()),
                    front=int(result.pareto[1:].sum()),
                    **dict(zip(OBJECTIVES, result.values[j], strict=True)),
                    **tests.get(j, {}),
                )


if __name__ == "__main__":
    rows = list(study())
    w = csv.DictWriter(
        sys.stdout,
        fieldnames=list(dict.fromkeys(k for row in rows for k in row)),
        lineterminator="\n",
    )
    w.writeheader()
    for row in rows:
        w.writerow(
            {
                k: (round(float(v), 6) if np.isfinite(v) else "")
                if isinstance(v, float)
                else v
                for k, v in row.items()
            }
        )
