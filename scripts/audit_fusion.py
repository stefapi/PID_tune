"""Audit directed transfers separately from hypothetical local neighbours."""

import csv
from pathlib import Path

import numpy as np


def read(name):
    with (Path(__file__).resolve().parents[1] / "data/reference" / name).open(
        newline=""
    ) as stream:
        return list(csv.DictReader(stream))


def audit():
    pairs = [r for r in read("fusion.csv") if int(r["changed"])]
    for method in dict.fromkeys(r["method"] for r in pairs):
        group = [r for r in pairs if r["method"] == method]
        pred = np.array([float(r["predicted_band"]) for r in group])
        obs = np.array([float(r["observed_band"]) for r in group])
        print(
            method,
            "correct direction, MAE (pp)",
            sum(pred * obs > 0),
            round(np.mean(abs(pred - obs)), 3),
        )
        error = np.array([float(r["delta_error"]) for r in group])
        print(
            method,
            "median, mean, max, wins, missing",
            np.round(
                [
                    np.median(error),
                    error.mean(),
                    error.max(),
                    sum(error < 100),
                    sum(not int(r["valid"]) for r in group),
                ],
                3,
            ),
        )
    rows = read("responses.csv")
    print(
        "grid",
        sum(int(r["alternatives"]) for r in rows),
        "unavailable",
        sum(bool(r["reason"]) for r in rows),
    )
    for k in ("residual_pct", "pilot_error", "residual_reference_pct"):
        print(k, np.median([float(r[k]) for r in rows]))
    candidates = read("relative.csv")
    for method in ("v8", "v16", "equal", "v17"):
        selected = [r for r in candidates if method in r["methods"].split()]
        print(method, len(selected), sum(int(r["passed"]) for r in selected))
    for group in (candidates, [r for r in candidates if int(r["selected"])]):
        print(
            "count, safe on test, pass",
            len(group),
            sum(int(r["test_safe"]) for r in group),
            sum(int(r["passed"]) for r in group),
        )


if __name__ == "__main__":
    audit()
