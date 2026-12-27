"""Check frozen differential predictions against individual sweep repetitions."""

import csv
import sys
from dataclasses import replace

import numpy as np
from differential import medoid_index
from multiflight import compatible, consensus_delta, controller, observe, reclose
from study_multiflight import ROOT, load

from pid_tune.analysis import chirp
from pid_tune.analysis.chain import chain


def filter_prediction(src, target, sessions):
    """Separate control for a change in D LPF2. Never pool these flights."""

    def stage(p):
        return next(x for x in chain(sessions[p.name]).stages if x.key == "dterm_lpf2")

    a = src.profile
    ratio = stage(target).transfer(src.hz) / stage(a).transfer(src.hz)
    kp, ki, kd = target.pid / a.pid
    changes = [
        reclose(m.injection, controller(m, np.ones(3)), (kp, ki, kd * ratio))
        - m.injection
        for m in src.rotations
    ]
    index = medoid_index(changes)
    return None if index is None else changes[index]


def study():
    flights, sessions = load()
    plans = []
    evidence = {}
    for dst in flights:
        target = dst.profile
        pool = []
        for source in flights:
            p = source.profile
            if not compatible(replace(p, filters=target.filters), target):
                continue
            key = p.name, p.axis
            if key not in evidence:
                evidence[key] = observe(source)
            src = evidence[key]
            if compatible(p, target):
                pool.append(src)
                continue
            fa, fb = dict(p.filters), dict(target.filters)
            if {k for k in fa.keys() | fb.keys() if fa.get(k) != fb.get(k)} == {
                "dterm_lpf2_static_hz"
            }:
                plans.append(
                    (
                        p,
                        target,
                        src.hz,
                        "PID+LPF2",
                        filter_prediction(src, target, sessions),
                    )
                )
        if len(pool) >= 2:
            for a in pool:
                if np.any(a.profile.pid != target.pid):
                    for sources in ([a], pool):
                        plans.append(
                            (
                                a.profile,
                                target,
                                a.hz,
                                str(len(sources)),
                                consensus_delta(sources, target, a.profile),
                            )
                        )

    refs = {}
    for name in sorted({p.name for plan in plans for p in plan[:2]}):
        sweeps = chirp.analyze_session(ROOT / "build/closed-loop", sessions[name])
        for axis in {p.axis for plan in plans for p in plan[:2] if p.name == name}:
            q = [x for x in sweeps if x.axis == axis and not x.reason]
            ref = chirp.combine(q)
            if ref is None or len(q) != 2:
                raise ValueError("sweeps")
            freq = ref.curve.frequency
            band = (freq >= 5) & (freq <= 60)
            refs[name, axis] = (
                freq[band],
                ref.curve.transfer[band],
                np.stack([x.curve.transfer[band] for x in q]),
            )
    for a, b, hz, method, pred in plans:
        f, x, left = refs[a.name, a.axis]
        g, y, right = refs[b.name, b.axis]
        if not all(np.allclose(hz, u, rtol=0.0002) for u in (f, g)):
            raise ValueError("incompatible cadence")
        mask = np.isfinite(x) & np.isfinite(y)
        if not mask.any():
            raise ValueError("no shared reference")

        def score(delta, pred=pred, mask=mask):
            if pred is None:
                return 100.0
            d = delta[mask]
            return 100 * np.linalg.norm(pred[mask] - d) / np.linalg.norm(d)

        scores = [score(v - u) for u in left for v in right]
        yield {
            "anchor": a.name,
            "target": b.name,
            "axis": a.axis,
            "method": method,
            "bins": int(mask.sum()),
            "abstain": int(pred is None),
            "mean_curve": round(score(y - x), 5),
            "best": round(min(scores), 5),
            "worst": round(max(scores), 5),
            "wins": sum(int(z < 100) for z in scores),
        }


if __name__ == "__main__":
    rows = list(study())
    w = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
