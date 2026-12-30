"""Reproduce the 1.0-A decision counts and screen for isolated gain changes."""

import csv
import json
import sys
from contextlib import closing
from itertools import combinations
from pathlib import Path

from qualify_beta import ROOT, corpus

from pid_tune import advisor
from pid_tune.importer import Library


def audit(cache: Path):
    flights = []
    with closing(Library(cache)) as library:
        for path in corpus():
            file = library.import_file(path)
            for raw in file["sessions"]:
                if not raw.get("arrow"):
                    continue
                s = dict(raw, file=file["file"], sha256=file["sha256"])
                result = advisor.analyze_session(cache, s)
                json.dumps(result, allow_nan=False)
                if result["excluded_events"]:
                    raise ValueError("Cache contains personal exclusions")
                rows = result["plan"]["gains"]["rows"]
                flights.append((s, {r["parameter"]: r["current"] for r in rows}))
                for row in rows:
                    yield [
                        path.name,
                        s["index"],
                        s["family"],
                        row["axis"],
                        row["gain"],
                        row["current"],
                        row["reason"],
                        json.dumps(row["proposal"], sort_keys=True),
                    ]
    for (a, x), (b, y) in combinations(flights, 2):
        if not a.get("craft") or not all(
            a.get(k) == b.get(k) for k in ("firmware", "board", "craft")
        ):
            continue
        changes = [key for key in x if x[key] != y[key]]
        print(a["file"], b["file"], len(changes), *changes, file=sys.stderr)


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "file",
            "session",
            "firmware_family",
            "axis",
            "gain",
            "current",
            "decision",
            "proposal",
        ]
    )
    writer.writerows(audit(ROOT / "build/gains-10a"))
