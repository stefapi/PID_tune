"""Audit all unordered pairs in an import batch, including reversal and alias handling."""

import csv
import json
import sys
from collections import Counter
from itertools import combinations

from pid_tune.analysis.configuration import compare, fingerprints
from pid_tune.storage.profiles import Flight, context


def rows(batch):
    flights = []
    for f in batch["files"]:
        for s in f.get("sessions", ()):
            if s.get("frames"):
                flights.append(
                    Flight(
                        (f["sha256"], s["offset"]),
                        dict(s, file=f["file"]) | context(s),
                        None,
                        None,
                        None,
                        0,
                    )
                )
    for a, b in combinations(flights, 2):
        data = list(compare(a, b))
        reverse = list(compare(b, a))
        for x, y in zip(data, reverse, strict=True):
            if (x.key, x.status, x.a, x.b, x.delta) != (
                y.key,
                y.status,
                y.b,
                y.a,
                None if y.delta is None else -y.delta,
            ):
                raise ValueError(f"Asymmetric comparison for {x.key}")
        ids = fingerprints(data)
        if ids != fingerprints(reverse)[::-1]:
            raise ValueError("Fingerprint mismatch")
        settings = [r for r in data if r.group not in ("hardware", "session")]
        totals = Counter(r.status for r in settings)
        yield {
            "file_a": a.log["file"],
            "session_a": a.log["index"],
            "file_b": b.log["file"],
            "session_b": b.log["index"],
            "same": totals["same"],
            "changed": totals["changed"],
            "unavailable": len(settings) - totals["same"] - totals["changed"],
            "changed_settings": " ".join(
                r.key for r in settings if r.status == "changed"
            ),
            "fingerprint_a": ids[0],
            "fingerprint_b": ids[1],
        }


if __name__ == "__main__":
    data = list(rows(json.load(sys.stdin)))
    if not data:
        raise SystemExit("At least two sessions are required")
    writer = csv.DictWriter(sys.stdout, fieldnames=list(data[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
