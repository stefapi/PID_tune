"""V31. Independent integer gains, temporal and full-flight validation."""

import csv

import numpy as np
from lpv import grid
from multiband import Experiment, search, summarize
from regimes import train
from study_closed_loop import AOS
from study_quad import ROOT, load

FILES = ("multiband_search", "multiband_validation", "multiband_grid")


def profile(pid):
    return " ".join(map(str, pid.ravel()))


def solve(sources, tests, base, mode, dense):
    experiments = [Experiment(bank, pid, base) for _, bank, pid in sources]
    names = " ".join(n for n, _, _ in sources)
    info = {
        "mode": mode,
        "dense": int(dense),
        "sources": names,
        "reference": profile(base),
    }
    refinement = (
        [Experiment(bank, pid, base, 10) for _, bank, pid in sources] if dense else []
    )
    target, counts = search(experiments, base, refinement)
    info.update(counts)
    info["candidate"] = profile(target) if target is not None else ""
    reports = []
    if target is not None:
        for role, items in (("train", sources), ("test", tests)):
            for name, bank, pid in items:
                exp = Experiment(
                    bank, pid, base, 2 if role == "train" and not dense else 10
                )
                reports.append(
                    {
                        "mode": mode,
                        "dense": int(dense),
                        "sources": names,
                        "role": role,
                        "flight": name,
                        "reference": profile(base),
                        "candidate": profile(target),
                        **summarize([exp.evaluate(target)]),
                    }
                )
    info["test_pass"] = int(
        bool(reports) and all(r["passes"] for r in reports if r["role"] == "test")
    )
    return info, reports


def study():
    flights = {f.name: f for f in load(battery=True)}
    search_rows, validation, baseline = [], [], []
    full = {n: (n, train(flights[n], flights[n].b), flights[n].pid) for n in AOS}
    for name, f in flights.items():
        fit = train(f, f.b[:, f.groups % 5 < 3])
        test = train(f, f.b[:, f.groups % 5 >= 3])
        exp = Experiment(fit, f.pid, f.pid)
        for target in grid(f.pid):
            baseline.append(
                {
                    "flight": name,
                    "candidate": profile(target),
                    **summarize([exp.evaluate(target)]),
                }
            )
        for dense in (False, True):
            info, rows = solve(
                [(name, fit, f.pid)], [(name, test, f.pid)], f.pid, "temporal", dense
            )
            search_rows.append(info)
            validation.extend(rows)
    for hold in AOS:
        sources = [full[n] for n in AOS if n != hold]
        # Absolute reference profiles are taken only from training flights.
        refs = {profile(pid): pid for _, _, pid in sources}
        for base in refs.values():
            for dense in (False, True):
                info, rows = solve(sources, [full[hold]], base, "multiflight", dense)
                search_rows.append({**info, "held_out": hold})
                validation.extend(rows)
    for row in search_rows:
        row.setdefault("held_out", "")
    return search_rows, validation, baseline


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
