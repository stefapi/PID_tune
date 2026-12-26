"""Audit the first five candidates per stop on the historical comparison groups."""

import csv
import sys
from collections import defaultdict

from diagnose_witnesses import REFERENCE, ROOT, pools

from pid_tune.analysis.witness_ranking import PROFILE, VISIBLE, rank
from pid_tune.analysis.witnesses import source


def rows(cache):
    groups = defaultdict(set)
    for left, right in REFERENCE:
        groups[left].add(right)
        groups[right].add(left)
    flights = list(pools(cache))
    names = {source(f.session): f.session["file"] for f in flights}
    for flight in flights:
        name = flight.session["file"]
        selected = [
            f for f in flights if f is flight or f.session["file"] in groups[name]
        ]
        confirmed = {source(f.session) for f in selected}
        for a in flight.stops:
            for strict in (False, True):
                result = rank(a, selected, strict=strict, confirmed=confirmed)
                row = {
                    "profile": PROFILE,
                    "file": name,
                    "frame": a.identity.anchor,
                    "axis": a.identity.axis,
                    "strict": int(strict),
                    "eligible": len(result.matches),
                    "visible": len(result.visible),
                    "motor_used": int(result.visible[0].components[-2].used)
                    if result.visible
                    else "",
                    "cell_used": int(result.visible[0].components[-1].used)
                    if result.visible
                    else "",
                }
                for i in range(VISIBLE):
                    candidate = ""
                    if i < len(result.visible):
                        match = result.visible[i]
                        b = match.comparison.candidate
                        candidate = f"{names[b.source]}#{b.identity.anchor} {match.distance:.6f}"
                    row[f"rank_{i + 1}"] = candidate
                yield row


if __name__ == "__main__":
    data = list(rows(ROOT / "build/response-audit"))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(data[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
