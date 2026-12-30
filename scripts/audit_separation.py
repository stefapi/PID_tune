"""Summarise V16 without merging prefix-calibrated and whole-flight scores."""

import csv
from pathlib import Path

import numpy as np


def read(name):
    with (Path(__file__).resolve().parents[1] / "data/reference" / name).open(
        newline=""
    ) as stream:
        return list(csv.DictReader(stream))


def audit():
    rows = read("separation.csv")
    diagnostics = read("gain.csv")
    for mode in ("standalone", "transfer"):
        group = [r for r in rows if r["mode"] == mode]
        diags = [r for r in diagnostics if r["mode"] == mode]
        print(
            mode,
            len(diags),
            "accepted",
            sum(r["v15_accepted"] == "True" for r in diags),
        )
        for name in dict.fromkeys(r["variant"] for r in group):
            sub = [r for r in group if r["variant"] == name]
            columns = (
                [float(r["explained"]) for r in sub],
                [float(r["explained"]) for r in sub if r["changed"] == "1"],
                [float(r["whole_explained"]) for r in sub if r["whole_explained"]],
            )
            print(name, *[round(np.mean(c), 3) if c else "-" for c in columns])
    for key in ("motor_gain", "joint_gain", "feedback_residual"):
        print(
            key,
            np.percentile(
                [float(r[key]) for r in diagnostics if r["changed"] == "1"],
                [0, 50, 100],
            ),
        )
    sweeps = read("injection.csv")
    for method in dict.fromkeys(r["method"] for r in sweeps):
        sub = [r for r in sweeps if r["method"] == method and r["changed"] == "1"]
        x = np.array(
            [
                [float(r[k] or np.nan) for k in ("absolute", "unchanged", "delta")]
                for r in sub
            ]
        )
        print(
            method,
            np.nanmedian(x, 0).round(2),
            "delta wins",
            sum(x[:, 2] < 100),
            "missing",
            sum(np.isnan(x[:, 2])),
            "median with fallback",
            np.median(np.nan_to_num(x[:, 2], nan=100)),
        )


if __name__ == "__main__":
    audit()
