"""V32. Stability diagnostics, adaptive minimax search and block uncertainty."""

import csv
from dataclasses import dataclass

import numpy as np
from loop_margins import Continuous, classify, margins
from multiband import Experiment, search, summarize
from regimes import train
from study_closed_loop import AOS
from study_multiband import profile
from study_physical import read
from study_quad import AXES, ROOT, load

FILES = ("stability_margins", "stability_search", "stability_validation")
KEYS = ("worst", "low", "middle", "high", "yaw", "effort", "peak")


def aggregate(values):
    score = summarize(values)
    return np.array([score[k] for k in KEYS])


class Joint:
    """Check all sources on the dense grid before refining survivors."""

    def __init__(self, experiments):
        self.items = experiments
        self.reference = experiments[0].reference
        self.count = 0

    def evaluate(self, target):
        fixed = [Experiment.evaluate(e, target) for e in self.items]
        if not summarize(fixed)["passes"]:
            return aggregate(fixed)
        self.count += 1
        return aggregate([e.evaluate(target) for e in self.items])


@dataclass
class Source:
    f: object
    mask: np.ndarray
    bank: object

    @classmethod
    def build(cls, f, mask):
        return cls(f, mask, train(f, f.b[:, mask]))

    def radius(self, base, target, center):
        values = []
        f = self.f
        for group in np.array_split(np.unique(f.groups[self.mask]), 5):
            keep = self.mask & ~np.isin(f.groups, group)
            sub = train(f, f.b[:, keep])
            values.append(Continuous(sub, f.pid, base).evaluate(target, screen=False))
        return np.quantile(abs(np.stack(values) - center), 0.9, axis=0)


def margin_rows(name, bank, original, target, role):
    for axis, stats in zip(AXES, margins(bank, original, target), strict=True):
        yield {
            "flight": name,
            "profile": profile(target),
            "role": role,
            "axis": axis,
            **stats,
        }


def solve(sources, test, base, mode, archive, diagnostics):
    names = " ".join(s.f.name for s in sources)
    info = {"mode": mode, "sources": names, "test": test.f.name, "base": profile(base)}
    dense = [Continuous(s.bank, s.f.pid, base) for s in sources]
    joint = Joint(dense)
    target, counts = search(
        [Experiment(s.bank, s.f.pid, base) for s in sources], base, [joint]
    )
    previous = archive[mode, names, profile(base)]
    winner = "" if target is None else profile(target)
    result = {
        **info,
        "v31": previous,
        "v32": winner,
        "dense_checks": counts["refined"],
        "adaptive_checks": joint.count,
    }
    rows = []
    for candidate in dict.fromkeys((previous, winner)):
        if not candidate:
            continue
        pid = np.array(candidate.split(), int).reshape(3, 3)
        scores = [e.evaluate(pid, screen=False) for e in dense]
        radius = np.max(
            [
                s.radius(base, pid, score)
                for s, score in zip(sources, scores, strict=True)
            ],
            axis=0,
        )
        held = Continuous(test.bank, test.f.pid, base)
        for role, experiments, values in (
            ("train", dense, scores),
            ("test", [held], [held.evaluate(pid, screen=False)]),
        ):
            fixed = aggregate([Experiment.evaluate(e, pid) for e in experiments])
            refined = aggregate(values)
            rows.append(
                {
                    **info,
                    "candidate": candidate,
                    "selected": int(candidate == winner),
                    "role": role,
                    **{f"fixed_{k}": v for k, v in zip(KEYS, fixed, strict=True)},
                    **summarize(values),
                    **{f"radius_{k}": v for k, v in zip(KEYS, radius, strict=True)},
                    "decision": classify(refined, radius),
                }
            )
        for label, p in (("base", base), ("candidate", pid)):
            diagnostics.extend(
                margin_rows(test.f.name, test.bank, test.f.pid, p, f"{mode}_{label}")
            )
    return result, rows


def study():
    archive = {
        (r["mode"], r["sources"], r["reference"]): r["candidate"]
        for r in read("multiband_search")
        if int(r["dense"])
    }
    flights = {f.name: f for f in load(battery=True)}
    diagnostics, plans, report = [], [], []
    full = {}
    for name, f in flights.items():
        whole = Source.build(f, np.ones(len(f.groups), bool))
        if name in AOS:
            full[name] = whole
        diagnostics.extend(margin_rows(name, whole.bank, f.pid, f.pid, "original"))
        mask = f.groups % 5 < 3
        plan, rows = solve(
            [Source.build(f, mask)],
            Source.build(f, ~mask),
            f.pid,
            "temporal",
            archive,
            diagnostics,
        )
        plans.append(plan)
        report.extend(rows)
    for hold in AOS:
        sources = [full[n] for n in AOS if n != hold]
        for base in {profile(s.f.pid): s.f.pid for s in sources}.values():
            plan, rows = solve(
                sources, full[hold], base, "multiflight", archive, diagnostics
            )
            plans.append(plan)
            report.extend(rows)
    return diagnostics, plans, report


if __name__ == "__main__":
    for name, rows in zip(FILES, study(), strict=True):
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
