"""V30. Compare LPV and local MIMO against frozen V29 references."""

import csv
from contextlib import closing

import numpy as np
from joint_loop import signals
from lpv import assess, close, metrics, models, ratios, scenarios, search
from regimes import features, train
from study_closed_loop import AOS
from study_instrumental import compare, cross_check
from study_multiflight import references
from study_quad import AXES, ROOT, load

from pid_tune.importer import Library

FILES = (
    "lpv_local",
    "lpv_changes",
    "lpv_cross",
    "lpv_grid",
    "lpv_validation",
    "lpv_transfer",
)


def local_test(f, m):
    test = f.b[:, f.groups % 5 == 4]
    r, y, u, _ = signals(test, f.rate, m.hz, m.signs)
    for name, args in models(m, features(f, test)):
        h, v, _ = close(*args, np.ones((3, 3)), pilot=True)

        def error(matrix, actual):
            pred = np.einsum("wfij,jwf->iwf", matrix, r)
            return (
                100
                * np.linalg.norm(actual - pred, axis=(1, 2))
                / np.linalg.norm(actual, axis=(1, 2))
            )

        gyro, motor = error(h, y), error(v, u)
        for j, axis in enumerate(AXES):
            yield {
                "flight": f.name,
                "axis": axis,
                "method": name,
                "gyro": gyro[j],
                "motor": motor[j],
            }


def freeze(flights, banks):
    plans = []
    for source in AOS:
        f = flights[source]
        bank = banks[source]
        for target in AOS:
            if source == target:
                continue
            pid = flights[target].pid
            curves = {
                name: tuple(
                    close(*args, ratio)[0].mean(0)
                    for ratio in (np.ones((3, 3)), ratios(f.pid, pid))
                )
                for name, args in models(bank, bank.x)
            }
            plans.append((source, target, f.pid, pid, bank.hz, curves))
    return plans


def profile(pid):
    return " ".join(map(str, pid[:2].ravel()))


def audit(bank, original, source, target):
    # Rebase BOTH profiles when the evaluation log used different gains.
    stress = scenarios(bank, subdivisions=10)
    base = ratios(original, source)
    new = ratios(original, target)
    score = assess(stress, metrics(stress, base), new)
    low = bank.hz <= 20

    def error(ratio):
        h = close(*stress, ratio)[0]
        return np.linalg.norm((np.eye(3) - h)[:, low, :, :2], axis=(1, 2))

    score["worst_low"] = 100 * (1 - error(new) / error(base)).min()
    return score


def review(row, transfer):
    checks = [t for t in transfer if t["source"] == row["flight"]]
    reasons = []
    if not row["selected"]:
        reasons.append("no_candidate")
    else:
        if not row["passes"]:
            reasons.append("held_out")
        if row["worst_low"] < 0:
            reasons.append("low_band")
        if not checks:
            reasons.append("no_witness")
        if any(not t["passes"] for t in checks):
            reasons.append("transfer")
        if any(t["worst_low"] < 0 for t in checks):
            reasons.append("transfer_low_band")
    return {
        **row,
        "witnesses": len(checks),
        "reasons": " ".join(reasons),
        "qualified": int(not reasons),
    }


def study():
    flights = {f.name: f for f in load(battery=True)}
    local, grid, validation = [], [], []
    choices = {}
    for f in flights.values():
        m = train(f, f.b[:, f.groups % 5 < 3])
        local.extend(local_test(f, m))
        results, best = search(m, f.pid)
        for n, (pid, row) in enumerate(results):
            grid.append(
                {
                    "flight": f.name,
                    "source": profile(f.pid),
                    "candidate": profile(pid),
                    **row,
                    "selected": int(n == best),
                }
            )
        target = f.pid if best is None else results[best][0]
        independent = train(f, f.b[:, f.groups % 5 >= 3])
        if best is not None:
            choices[f.name] = target
        score = audit(independent, f.pid, f.pid, target)
        validation.append(
            {
                "flight": f.name,
                "source": profile(f.pid),
                "candidate": profile(target),
                "selected": int(best is not None),
                "fallbacks": sum(
                    loop is independent.loops[0] for loop in independent.loops[1:]
                ),
                **score,
            }
        )
    banks = {name: train(flights[name], flights[name].b) for name in AOS}
    plans = freeze(flights, banks)
    transfer = []
    for name in AOS:
        if name not in choices:
            continue
        pid = flights[name].pid
        for other in AOS:
            if other == name:
                continue
            score = audit(banks[other], flights[other].pid, pid, choices[name])
            transfer.append(
                {
                    "source": name,
                    "witness": other,
                    "candidate": profile(choices[name]),
                    **score,
                }
            )
    with closing(Library(ROOT / "build/closed-loop")) as library:
        sessions = {
            n: library.import_file(ROOT / "data/blackbox/chirp" / n)["sessions"][0]
            for n in AOS
        }
    refs = references(sessions)
    return (
        local,
        list(compare(plans, refs)),
        list(cross_check(plans, sessions, refs)),
        grid,
        [review(row, transfer) for row in validation],
        transfer,
    )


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
