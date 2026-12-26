"""Count eligibility edges and compare maximum cardinality with the historical prototype."""

import csv
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

from pid_tune.analysis.witnesses import PROFILE, compare, load
from pid_tune.importer import Library

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = {
    ("20250907_aosmini_00.bbl", "20250918_aosmini_00.bbl"): (7, 6),
    ("20250907_aosmini_00.bbl", "20250918_aosmini_01.bbl"): (8, 7),
    ("20250918_aosmini_00.bbl", "20250918_aosmini_01.bbl"): (8, 7),
    ("20250907_flipmini_00.bbl", "20250908_flipmini_00.bbl"): (8, 6),
}


def cardinality(edges):
    """Maximum disjoint pairs across two flights, never used by the UI."""
    assigned = {}

    def add(i, seen):
        for j in edges[i]:
            if j in seen:
                continue
            seen.add(j)
            if j not in assigned or add(assigned[j], seen):
                assigned[j] = i
                return True
        return False

    return sum(add(i, set()) for i in range(len(edges)))


def pools(cache):
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            record = library.import_file(path)
            s = dict(record["sessions"][0], file=path.name, sha256=record["sha256"])
            yield load(cache, s)


def rows(cache):
    flights = list(pools(cache))
    for i, a in enumerate(flights):
        for j, b in enumerate(flights[i:], i):
            key = (a.session["file"], b.session["file"])
            if i != j and key not in REFERENCE:
                continue
            for strict in (False, True):
                edges = [[] for _ in a.stops]
                reasons = Counter()
                plateau = 0
                for x, stop in enumerate(a.stops):
                    for y, candidate in enumerate(b.stops):
                        if i == j and x >= y:
                            continue
                        result = compare(stop, candidate, strict=strict, confirmed=True)
                        if result.eligible:
                            edges[x].append(y)
                            plateau += int(stop.plateau or candidate.plateau)
                        reasons.update(result.refusals)
                yield {
                    "profile": PROFILE,
                    "a": a.session["file"],
                    "b": b.session["file"],
                    "strict": int(strict),
                    "stops_a": len(a.stops),
                    "stops_b": len(b.stops),
                    "pairs": sum(map(len, edges)),
                    "plateau": plateau,
                    "disjoint": cardinality(edges) if i != j else "",
                    "prototype": REFERENCE[key][strict] if i != j else "",
                    "refusals": " ".join(
                        f"{k}={v}" for k, v in sorted(reasons.items())
                    ),
                }


if __name__ == "__main__":
    data = list(rows(ROOT / "build/response-audit"))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(data[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
