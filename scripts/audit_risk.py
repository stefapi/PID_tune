"""Descriptive audit. Deduplicate repeated preferences for physical outcomes."""

import csv
from pathlib import Path

import numpy as np


def audit(rows):
    errors = {
        (r["target"], r["axis"]): [float(r[k]) for k in ("global_error", "local_error")]
        for r in rows
    }
    pairs = np.array(list(errors.values()))
    print(
        "Mean acceleration errors",
        pairs.mean(0),
        "local wins",
        sum(pairs[:, 1] < pairs[:, 0]),
    )
    for axis in sorted({k[1] for k in errors}):
        print(axis, np.mean([v for k, v in errors.items() if k[1] == axis], 0))
    for version in dict.fromkeys(r["version"] for r in rows):
        group = [r for r in rows if r["version"] == version and int(r["candidate"])]
        selected = [r for r in group if int(r["selected"])]
        print(
            version,
            "selected",
            len(selected),
            "within",
            sum(int(r["test_budget"]) for r in selected),
            "beneficial",
            sum(int(r["beneficial"]) for r in selected),
        )
        forecasts = [r for r in group if r["clip_risk"]]
        if not forecasts:
            continue
        physical = {(r["target"], r["axis"], r["candidate"]): r for r in forecasts}
        clip = [
            (float(r["clip_risk"]), int(float(r["test_clip_pp"]) > 0))
            for r in physical.values()
        ]
        benefit = [
            (float(r["benefit_probability"]), int(r["beneficial"])) for r in forecasts
        ]
        for label, events in (("clip", clip), ("benefit", benefit)):
            print(
                label,
                len(events),
                "observed",
                sum(y for _, y in events),
                "expected",
                sum(p for p, _ in events),
                "Brier",
                np.mean([(p - y) ** 2 for p, y in events]),
            )


if __name__ == "__main__":
    with (Path(__file__).resolve().parents[1] / "data/reference/risk.csv").open(
        newline=""
    ) as stream:
        audit(list(csv.DictReader(stream)))
