"""Measure coverage, constraint violations and preference transfer separately."""

import csv
from pathlib import Path

import numpy as np
from pareto import OBJECTIVES, utilities


def utility(row, prefix=""):
    values = np.array([[float(row[prefix + k]) for k in OBJECTIVES]])
    return utilities(values)[row["preference"]][0]


def audit(rows):
    for version in dict.fromkeys(r["version"] for r in rows):
        subset = [r for r in rows if r["version"] == version]
        chosen = [r for r in subset if int(r["candidate"])]
        passed = [r for r in chosen if int(r["test_budget"])]
        beneficial = [r for r in passed if utility(r, "test_") > 0]
        yield {
            "version": version,
            "decisions": len(subset),
            "changes": len(chosen),
            "violations": len(chosen) - len(passed),
            "within": len(passed),
            "beneficial": len(beneficial),
        }


if __name__ == "__main__":
    with (Path(__file__).resolve().parents[1] / "data/reference/transfer.csv").open(
        newline=""
    ) as stream:
        for summary in audit(list(csv.DictReader(stream))):
            print(summary)
