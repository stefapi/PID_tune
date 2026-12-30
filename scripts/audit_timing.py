"""Reproduce the delay and out-of-sample predictability summaries."""

import csv
from pathlib import Path

import numpy as np


def read(name):
    with (Path(__file__).resolve().parents[1] / "data/reference" / name).open(
        newline=""
    ) as stream:
        return list(csv.DictReader(stream))


def audit():
    paths = read("delays.csv")
    for kind in ("motor", "direct", "body", "corrected"):
        subset = [r for r in paths if r["path"] == kind and r["regime"] == "all"]
        lag = [float(r["delay"]) for r in subset]
        width = [float(r["high"]) - float(r["low"]) for r in subset]
        print(
            kind,
            "min/median/max",
            np.percentile(lag, [0, 50, 100]),
            "median width",
            np.median(width),
        )
    rows = read("timing.csv")
    for split in ("groups", "flight"):
        group = [r for r in rows if r["split"] == split]
        for name in dict.fromkeys(r["variant"] for r in group):
            selected = [r for r in group if r["variant"] == name]
            ref = "single" if selected[0]["signal"] == "rpm_squared" else "v13"
            baseline = [r for r in group if r["variant"] == ref]
            x = np.array(
                [
                    [
                        float(r[k])
                        for k in (
                            "relative",
                            "explained_pct",
                            "correlation",
                            "oracle_explained_pct",
                        )
                    ]
                    for r in selected
                ]
            )
            wins = sum(
                float(a["relative"]) < float(b["relative"])
                for a, b in zip(selected, baseline, strict=True)
            )
            print(split, name, len(selected), wins, x.mean(0).round(3))
            if split == "flight" and name in ("v13", "filter_variable", "joint_linear"):
                for axis in ("roll", "pitch", "yaw"):
                    z = x[[r["axis"] == axis for r in selected]]
                    print(
                        axis,
                        z.mean(0).round(3),
                        "worst explained",
                        round(z[:, 1].min(), 2),
                    )

    calibration = read("calibration.csv")
    for match in ("0", "1"):
        for category, data in (
            ("full", rows),
            ("fixed", calibration),
            ("calibrated", calibration),
        ):
            subset = [
                float(r["explained_pct"])
                for r in data
                if r.get("split", "flight") == "flight"
                and r["pid_match"] == match
                and r["variant"] == "joint_linear"
                and r.get("method", "full") == category
            ]
            print("PID match", match, category, len(subset), round(np.mean(subset), 3))
    for label in dict.fromkeys(r["variant"] for r in calibration):
        group = [r for r in calibration if r["variant"] == label]
        scores = np.array(
            [[float(r[k]) for k in ("relative", "explained_pct")] for r in group]
        ).reshape(-1, 2, 2)
        print(
            label,
            "fixed vs calibrated",
            scores.mean(0).round(3),
            "wins",
            sum(scores[:, 1, 0] < scores[:, 0, 0]),
        )


if __name__ == "__main__":
    audit()
