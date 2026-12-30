"""Summarize T28 raw bias and refusals separately, including missing estimates."""

import csv
import sys
from itertools import groupby
from operator import itemgetter
from pathlib import Path
from statistics import median

from pid_tune.analysis.identification import METRICS


def summarize(rows):
    key = itemgetter("system", "scenario", "method")
    for (system, scenario, method), batch in groupby(sorted(rows, key=key), key):
        group = list(batch)
        fitted = [r for r in group if r["test_rmse"]]

        def middle(field, records=fitted):
            values = [float(r[field]) for r in records if r[field]]
            return round(median(values), 4) if values else None

        row = {
            "system": system,
            "scenario": scenario,
            "method": method,
            "total": len(group),
            "predictions": len(fitted),
            "beats_delay": sum(
                float(r["test_rmse"]) < float(r["delayed_rmse"]) for r in fitted
            ),
            "median_rmse": middle("test_rmse"),
            "median_delayed_rmse": middle("delayed_rmse"),
            "median_negative_energy": middle("negative_energy"),
        }
        for k in METRICS:
            row[k + "_raw"] = sum(bool(r[k]) for r in fitted)
            row[k + "_median_bias"] = middle(k + "_bias")
            row[k + "_refused_pct"] = round(
                100 * sum(bool(r[k + "_refusal"]) for r in group) / len(group), 2
            )
        monotone = system in ("critical", "delay")
        false = [
            r for r in fitted if r["overshoot_pct"] and float(r["overshoot_pct"]) > 2
        ]
        row["false_peaks_raw"] = len(false) if monotone else None
        row["false_peaks_retained"] = (
            sum(not r["overshoot_pct_refusal"] for r in false) if monotone else None
        )
        yield row


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "data/reference/diagnostic-fir.csv"
    with path.open(newline="") as stream:
        data = list(summarize(csv.DictReader(stream)))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(data[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
