"""Descriptive calibration on held-out outcomes. Preference rows are correlated."""

import csv
from pathlib import Path

import numpy as np


def audit(rows):
    for mode in ("local", "transfer"):
        group = [r for r in rows if r["mode"] == mode]
        for label in [*dict.fromkeys(r["preference"] for r in group), "all"]:
            subset = [r for r in group if label == "all" or r["preference"] == label]
            changes = [
                r for r in subset if int(r["candidate"]) and r["test_pass"] != ""
            ]
            if mode == "local":
                old = [r for r in subset if r.get("v17_candidate")]
                print(
                    "V17 rescored",
                    label,
                    len(old),
                    sum(int(r["v17_pass"]) for r in old),
                )
            if not changes:
                print(mode, label, "no scored change")
                continue
            observed = np.array([int(r["test_pass"]) for r in changes])
            probs = np.array(
                [[float(r[k]) for k in ("confidence", "pooled")] for r in changes]
            )
            print(
                mode,
                label,
                "decisions/chosen/passed",
                len(subset),
                len(changes),
                observed.sum(),
                "mean forecast",
                round(probs[:, 0].mean(), 3),
                "Brier stratified/pooled",
                np.mean((probs - observed[:, None]) ** 2, axis=0).round(4),
            )
        if mode == "transfer" and changes:
            cross = np.array([float(r["cross_confidence"]) for r in changes])
            unanimous = cross == 0.75
            print(
                "cross replay mean, Brier",
                cross.mean(),
                np.mean((cross - observed) ** 2),
            )
            print("unanimous, passed", unanimous.sum(), observed[unanimous].sum())
        cases = {}
        for r in group:
            cases.setdefault((r["target"], r["axis"]), set()).add(int(r["candidate"]))
        print(
            "distinct changes",
            sum(len(ids - {0}) for ids in cases.values()),
            "cases with differing decisions",
            sum(len(ids) > 1 for ids in cases.values()),
        )


if __name__ == "__main__":
    with (Path(__file__).resolve().parents[1] / "data/reference/preferences.csv").open(
        newline=""
    ) as stream:
        audit(list(csv.DictReader(stream)))
