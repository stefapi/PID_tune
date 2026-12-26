"""Audit the common measurement horizon on the five visible neighbors per stop."""

import csv
import sys
from collections import defaultdict

from diagnose_witnesses import REFERENCE, ROOT, pools

from pid_tune.analysis.paired_stops import align, read_side
from pid_tune.analysis.witness_ranking import rank
from pid_tune.analysis.witnesses import source
from pid_tune.storage.annotations import pair_exclusions


def rows(cache):
    flights = list(pools(cache))
    sessions = {source(f.session): f.session for f in flights}
    groups = defaultdict(set)
    for left, right in REFERENCE:
        groups[left].add(right)
        groups[right].add(left)
    sides = {}

    def response(stop):
        key = (stop.source, stop.identity)
        if key not in sides:
            sides[key] = read_side(cache, sessions[stop.source], stop)
        return sides[key]

    for flight in flights:
        selected = [
            f
            for f in flights
            if f is flight or f.session["file"] in groups[flight.session["file"]]
        ]
        for origin in flight.stops:
            result = rank(
                origin,
                selected,
                confirmed=set(sessions),
                excluded=pair_exclusions(cache, origin),
            )
            for index, m in enumerate(result.visible, 1):
                b = m.comparison.candidate
                pair = align(response(origin), response(b))
                record = {
                    "profile": pair.method,
                    "source": pair.a.file,
                    "frame_a": origin.identity.anchor,
                    "rank": index,
                    "witness": pair.b.file,
                    "frame_b": b.identity.anchor,
                    "axis": origin.identity.axis,
                    "end_a": pair.a.end,
                    "end_b": pair.b.end,
                    "ms_a": pair.a.duration_ms,
                    "ms_b": pair.b.duration_ms,
                    "common_ms": pair.a.response.duration_ms,
                }
                for row, reverse in zip(
                    pair.metrics, pair.swapped().metrics, strict=True
                ):
                    if row.delta is not None and row.delta != -reverse.delta:
                        raise ValueError("Asymmetric delta")
                    record["delta_" + row.key] = (
                        round(row.delta, 6) if row.delta is not None else None
                    )
                yield record


if __name__ == "__main__":
    data = list(rows(ROOT / "build/response-audit"))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(data[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
