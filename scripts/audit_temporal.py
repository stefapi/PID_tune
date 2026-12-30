"""Average matched source/target comparisons with equal weight."""

import csv
from pathlib import Path

import numpy as np


def audit(rows):
    for split, subset in (
        ("flight", "all"),
        ("flight", "recovery"),
        ("groups", "all"),
        ("groups", "recovery"),
    ):
        data = [r for r in rows if r["split"] == split and r["subset"] == subset]
        for axis in ("all", "roll", "pitch", "yaw"):
            if axis != "all" and (split, subset) != ("flight", "all"):
                continue
            table = {}
            for r in data:
                if axis == "all" or axis == r["axis"]:
                    table.setdefault(r["variant"], {})[
                        r["source"], r["target"], r["axis"]
                    ] = [
                        float(r[k]) for k in ("relative", "rmse", "mae", "correlation")
                    ]
            for variant, values in table.items():
                wins = sum(v[0] < table["v13"][k][0] for k, v in values.items())
                print(
                    split,
                    subset,
                    axis,
                    variant,
                    len(values),
                    wins,
                    np.mean(list(values.values()), 0).round(4),
                )


if __name__ == "__main__":
    with (Path(__file__).resolve().parents[1] / "data/reference/temporal.csv").open(
        newline=""
    ) as stream:
        audit(list(csv.DictReader(stream)))
