"""V11 multi-flight Pareto benchmark. Freeze all fronts before opening test signals."""

import csv
import sys
from dataclasses import dataclass

import numpy as np
from hybrid import anchored, forecast
from multiflight import compatible, observe
from multiflight_search import frequency_scores, select, trial
from pareto import BUDGET, OBJECTIVES, dynamics, reduction, search
from robust import assess, grid
from study_multiflight import load, references
from uncertainty import learn


@dataclass
class Plan:
    dst: object
    trials: list
    scales: np.ndarray
    result: object
    v10: int


def plans(flights, sessions):
    evidence = {}
    for dst in flights:
        p = dst.profile
        pool = [s for s in flights if compatible(s.profile, p)]
        if len(pool) < 2:
            continue
        cases = []
        for src in pool:
            key = src.profile.name, p.axis
            if key not in evidence:
                evidence[key] = observe(src)
            cases.append(trial(src, evidence[key], p, sessions[src.profile.name]))
        scales = grid(p.pid)
        (old, _), _ = select(cases)
        yield Plan(dst, cases, scales, search(cases, scales), old)


def heldout(plan, session, ref, *, indices=None):
    """Test only frozen alternatives. No sorting or optimisation on the target."""
    dst = plan.dst
    p = dst.profile
    b = dst.blocks[:, dst.blocks[0].std(1) >= 5]
    hz, h = ref
    expected = np.fft.rfftfreq(b.shape[-1], 1 / p.rate)
    if not np.allclose(hz, expected[(expected >= 5) & (expected <= 60)]):
        raise ValueError("grid")
    if indices is None:
        indices = np.flatnonzero(plan.result.pareto)
    if not len(indices):
        return
    fit = learn(dst.blocks, dst.groups, session, p.axis)
    for start in range(0, len(indices), 4):
        ids = [0, *[int(j) for j in indices[start : start + 4] if j]]
        if len(ids) == 1:
            continue
        scales = plan.scales[ids]
        dyn = np.minimum.reduce(
            [dynamics(body.model, scales) for body in (fit.baseline, fit.weighted)]
        )
        valid = np.ones(len(ids), bool)
        values = []
        clip = []
        for t in plan.trials:
            scores = assess(
                t.models, b, scales, np.expm1(t.record.fit.predict(b)), (17, 23, 31, 43)
            )
            valid &= scores.admissible().all(0)
            pilot, _ = frequency_scores(t.loops, scales, b, p.rate)
            loops = anchored(t.loops, h)
            band = np.array([forecast(loops, s).worst for s in scales])
            values.append(
                np.column_stack(
                    [
                        scores.gains().min(0),
                        pilot,
                        band,
                        dyn,
                        reduction(scores.effort).min(0),
                    ]
                )
            )
            clip.append(100 * (scores.clip - scores.clip[:, 0:1]).max(0))
        y = np.minimum.reduce(values)
        excess = np.maximum.reduce(clip)
        for k, j in enumerate(ids[1:], start=1):
            yield (
                j,
                {
                    **{
                        "test_" + key: v
                        for key, v in zip(OBJECTIVES, y[k], strict=True)
                    },
                    "test_clip_pp": excess[k],
                    "test_admissible": int(valid[k]),
                    "test_budget": int(valid[k] and (y[k] >= -BUDGET).all()),
                },
            )


def study():
    flights, sessions = load()
    frozen = list(plans(flights, sessions))
    refs = references(sessions)
    for plan in frozen:
        p = plan.dst.profile
        result = plan.result
        tests = dict(heldout(plan, sessions[p.name], refs[p.name, p.axis]))
        for j, values in enumerate(result.values):
            yield {
                "target": p.name,
                "axis": p.axis,
                "candidate": j,
                "baseline_valid": int(result.feasible[0]),
                "feasible": int(result.feasible[j]),
                "front": int(result.pareto[j]),
                "compact": int(result.compact[j]),
                "within": int(result.pareto[j] and (values >= -BUDGET).all()),
                "v10": int(j == plan.v10),
                "preferences": " ".join(k for k, i in result.choices.items() if i == j),
                "clip_pp": result.clip[j],
                **dict(zip(OBJECTIVES, values, strict=True)),
                **tests.get(j, {}),
            }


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
