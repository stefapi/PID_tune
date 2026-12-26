"""Reproduce the Acro stop and throttle response audit, retaining partial results."""

import csv
import sys
from contextlib import closing
from pathlib import Path

from pid_tune.analysis.events import analyze_session
from pid_tune.importer import Library

ROOT = Path(__file__).resolve().parents[1]


def rows(cache):
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            for s in library.import_file(path)["sessions"]:
                for e in analyze_session(cache, s).events:
                    info = {
                        "file": path.name,
                        "session": s["index"],
                        "frame": e.anchor,
                        "at_us": e.at_us,
                        "kind": e.kind,
                        "axis": e.axis,
                        "direction": e.direction,
                    }
                    if e.kind == "stop":
                        r = e.response
                        if not r:
                            yield {**info, "end": "missing"}
                            continue
                        yield {
                            **info,
                            "end": r.end,
                            "duration_ms": r.duration_ms,
                            "command": r.command,
                            "maximum_deg": r.maximum_deg,
                            "maximum_ms": r.maximum_ms,
                            "return_deg": r.return_deg,
                            "overshoot_deg": r.overshoot_deg,
                            "inverse_dps": r.inverse_dps,
                            "inverse_ms": r.inverse_ms,
                            "target_at_peak": r.target_at_peak,
                            "opposing_input": r.opposing_input,
                            "inverse_held": r.inverse_held,
                            "rebound_candidate": r.rebound,
                            "settled_ms": r.settled_ms,
                            "rms": r.rms,
                            "margin": r.margin,
                            "contacts": len(r.contacts),
                            "simultaneous": r.simultaneous,
                        }
                    for b in e.bands:
                        yield {
                            **info,
                            "axis": b.axis,
                            "end": b.reason or "paired",
                            "gyro_before": b.gyro[0] if b.gyro else None,
                            "gyro_after": b.gyro[1] if b.gyro else None,
                            "target_before": b.target[0] if b.target else None,
                            "target_after": b.target[1] if b.target else None,
                        }


if __name__ == "__main__":
    data = list(rows(ROOT / "build/response-audit"))
    writer = csv.DictWriter(
        sys.stdout,
        fieldnames=list(dict.fromkeys(k for row in data for k in row)),
        lineterminator="\n",
    )
    writer.writeheader()
    for row in data:
        writer.writerow(
            {k: round(v, 5) if isinstance(v, float) else v for k, v in row.items()}
        )
