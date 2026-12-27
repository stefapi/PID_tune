"""V13: compare frozen probabilistic decisions against V11 and V12."""

import csv
import sys

import numpy as np
from flight_risk import identify_regimes, predict
from pareto import BUDGET, OBJECTIVES, utilities
from study_multiflight import load, references
from study_pareto import heldout, plans
from study_transfer import transfer


def choose(eligible, utility, risk, prob):
    valid = eligible & (utility > 0) & (risk <= 0.05) & (prob >= 0.65)
    return max(np.flatnonzero(valid), key=lambda j: (prob[j], utility[j]), default=0)


def freeze(original):
    plan, variants, _ = transfer(original)
    result = plan.result
    models = [identify_regimes(t) for t in plan.trials]
    eligible = result.pareto & (result.values >= -BUDGET).all(1)
    ids = np.r_[0, np.flatnonzero(eligible[1:]) + 1]
    values = result.values[ids]
    choices = {k: variants[k].choices for k in ("v11", "v12")}
    stats = {}
    if len(ids) > 1:
        for name, local in (("global", False), ("v13", True), ("stress", True)):
            risk, prob = predict(
                plan.trials,
                models,
                plan.scales[ids],
                values,
                local,
                stress=name == "stress",
            )
            choices[name] = {}
            for p, u in utilities(values).items():
                j = choose(ids != 0, u, risk, prob[p])
                choices[name][p] = int(ids[j])
                for i in range(1, len(ids)):
                    stats[name, p, int(ids[i])] = (risk[i], prob[p][i], u[i])
    else:
        for name in ("global", "v13", "stress"):
            choices[name] = dict.fromkeys(result.choices, 0)
    return plan, models, choices, stats


def study():
    flights, sessions = load()
    frozen = [freeze(plan) for plan in plans(flights, sessions)]
    refs = references(sessions)
    for plan, models, choices, stats in frozen:
        p = plan.dst.profile
        ids = sorted(
            {j for c in choices.values() for j in c.values() if j}
            | {k[2] for k in stats}
        )
        tests = dict(heldout(plan, sessions[p.name], refs[p.name, p.axis], indices=ids))
        base, local = np.mean([m.errors(plan.dst.blocks) for m in models], 0)
        for version, selection in choices.items():
            for pref, j in selection.items():
                candidates = {j} | {k[2] for k in stats if k[:2] == (version, pref)}
                for index in sorted(candidates):
                    row = {
                        "target": p.name,
                        "axis": p.axis,
                        "version": version,
                        "preference": pref,
                        "candidate": index,
                        "selected": int(index == j),
                        "global_error": base,
                        "local_error": local,
                        "baseline_valid": int(plan.result.feasible[0]),
                    }
                    if (version, pref, index) in stats:
                        risk, prob, u = stats[version, pref, index]
                        row.update(clip_risk=risk, benefit_probability=prob, utility=u)
                    if index:
                        test = tests[index]
                        score = utilities(
                            np.array([[test["test_" + key] for key in OBJECTIVES]])
                        )[pref][0]
                        row.update(
                            test_utility=score,
                            beneficial=int(test["test_budget"] and score > 0),
                            **test,
                        )
                    yield row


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
