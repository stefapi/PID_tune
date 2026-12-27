"""V35. Select with training blocks, audit on untouched gestures."""

import csv
from contextlib import closing

import numpy as np
from pid_risk import evaluate, events, probabilities, select
from study_physical import read
from study_quad import ROOT, load
from wideband import Filters

from pid_tune.importer import Library

FILES = ("risk_profiles", "risk_calibration")
EVENTS = ("improve", "degrade", "noise", "peak", "joint")


def study():
    archive = read("vibration_front")
    results = []
    calibration = []
    with closing(Library(ROOT / "build/closed-loop")) as library:
        for index, f in enumerate(load(battery=True)):
            session = library.import_file(ROOT / "data/blackbox/chirp" / f.name)[
                "sessions"
            ][0]
            current = Filters.read(session)
            filters = {s.cutoffs: s for s in current.grid()}
            rows = [r for r in archive if r["flight"] == f.name]
            options = [
                (
                    np.array(r["pid"].split(), int).reshape(3, 3),
                    filters[int(r["gyro_hz"]), int(r["d_hz"])],
                )
                for r in rows
            ]
            mask = f.groups % 5 < 3
            rates, intervals = probabilities(
                f, mask, current, options, np.random.default_rng(3500 + index)
            )
            best, admissible = select(rates, intervals)
            held = evaluate(f, f.b[:, ~mask], current, options, 10)
            realized = events(held)
            for i, r in enumerate(rows):
                results.append(
                    {
                        **{k: r[k] for k in ("flight", "pid", "gyro_hz", "d_hz")},
                        "selected": int(i == best),
                        "admissible": int(i == best and admissible),
                        **dict(
                            zip(("p10", "median", "p90"), intervals[i], strict=True)
                        ),
                        **{"p_" + k: v for k, v in zip(EVENTS, rates[i], strict=True)},
                        **{
                            "test_" + k: int(v)
                            for k, v in zip(EVENTS, realized[i], strict=True)
                        },
                        "test_gain": held[i, 0],
                        "test_motor": held[i, 1],
                        "test_sensitivity": held[i, 2],
                    }
                )
            for j, event in enumerate(EVENTS):
                calibration.append(
                    {
                        "flight": f.name,
                        "event": event,
                        "n": len(rows),
                        "forecast": rates[:, j].mean(),
                        "observed": realized[:, j].mean(),
                        "brier": np.mean((rates[:, j] - realized[:, j]) ** 2),
                    }
                )
    return results, calibration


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
