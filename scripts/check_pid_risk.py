"""Disentangle changes in gesture groups and operating-point resolution."""

import csv
from contextlib import closing

import numpy as np
from pid_risk import evaluate
from study_physical import read
from study_quad import ROOT, load
from wideband import Filters

from pid_tune.importer import Library


def audit():
    selected = {r["flight"]: r for r in read("risk_profiles") if int(r["selected"])}
    with closing(Library(ROOT / "build/closed-loop")) as library:
        for f in load(battery=True):
            session = library.import_file(ROOT / "data/blackbox/chirp" / f.name)[
                "sessions"
            ][0]
            current = Filters.read(session)
            row = selected[f.name]
            pid = np.array(row["pid"].split(), int).reshape(3, 3)
            new = next(
                x
                for x in current.grid()
                if x.cutoffs == (int(row["gyro_hz"]), int(row["d_hz"]))
            )
            train = f.groups % 5 < 3
            for role, mask in (("train", train), ("test", ~train)):
                for sub in (2, 10):
                    gain, noise, peak, passes = evaluate(
                        f, f.b[:, mask], current, [(pid, new)], sub
                    )[0]
                    if (
                        role == "test"
                        and sub == 10
                        and not np.isclose(gain, float(row["test_gain"]), atol=1e-7)
                    ):
                        raise ValueError("inconsistent validation")
                    yield {
                        "flight": f.name,
                        "role": role,
                        "scenarios": 10 * (2 * sub + 1),
                        "gain": round(gain, 9),
                        "noise": round(noise, 9),
                        "peak": round(peak, 9),
                        "passes": int(passes),
                    }


if __name__ == "__main__":
    rows = list(audit())
    with (ROOT / "build/risk_resolution.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
