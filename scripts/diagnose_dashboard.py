"""Reproduce the full-session dashboard on the local Blackbox corpus."""

import csv
import sys
from contextlib import closing
from pathlib import Path

from pid_tune.advisor import inspect_session
from pid_tune.analysis.dashboard import summarize
from pid_tune.importer import Library

ROOT = Path(__file__).resolve().parents[1]


def rows(cache):
    paths = sorted((ROOT / "data/blackbox/chirp").glob("*.bbl"))
    with closing(Library(cache)) as library:
        for path in [
            *paths,
            ROOT / "data/blackbox/good_tune.bbl",
            ROOT / "data/blackbox/stock_tune.bfl",
        ]:
            record = library.import_file(path)
            for s in record["sessions"]:
                if s.get("frames"):
                    yield from session_rows(
                        cache, dict(s, file=path.name, sha256=record["sha256"])
                    )


def session_rows(cache, s):
    stages = {}

    def receive(key, result):
        stages[key] = summarize(key, result)

    advisor, _ = inspect_session(cache, s, publish=receive)
    timeline, counts, excluded = stages["events"]
    report, bands = stages["diagnostics"]
    for axis in stages["tracking"].axes:
        name = axis.axis
        band = bands[0][name]
        events = counts[name]
        cards = [c for c in advisor["cards"] if c["scope"]["axis"] == name]
        yield {
            "file": s["file"],
            "session": s["index"],
            "axis": name,
            "events_session": len(timeline.events),
            "excluded_session": excluded,
            "complete_stops": events.complete,
            "rebounds": events.rebounds,
            "tracking_rms_dps": round(axis.metrics.rms, 4) if axis.metrics else None,
            "tracking_blockers": " ".join(axis.blockers),
            "gyro_source": report.spectra[name].source if band else None,
            "gyro_low_hz": band[0] if band else None,
            "gyro_high_hz": band[1] if band else None,
            "gyro_rms_dps": round(band[2], 4) if band else None,
            "diagnostics": sum(c.axis == name for c in report.cards),
            "review": sum(c["status"] == "review" for c in cards),
            "insufficient": sum(c["status"] == "insufficient" for c in cards),
            "no_deviation": sum(c["status"] == "no_deviation" for c in cards),
        }


if __name__ == "__main__":
    data = list(rows(ROOT / "build/response-audit"))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(data[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
