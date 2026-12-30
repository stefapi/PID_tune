"""Compare native event anchors to the frozen command-stop prototype."""

import csv
import sys
from contextlib import closing
from pathlib import Path

from pid_tune.analysis.events import analyze_session
from pid_tune.importer import Library

ROOT = Path(__file__).resolve().parents[1]


def rows(cache):
    with (ROOT / "data/reference/arrets-reference.csv").open() as f:
        reference = list(csv.DictReader(f))
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            s = library.import_file(path)["sessions"][0]
            report = analyze_session(cache, s)
            old = {
                (r["axis"], int(r["at_us"]))
                for r in reference
                if r["file"] == path.name
            }
            events = report.events
            stops = [e for e in events if e.kind == "stop"]
            new = {(e.axis, e.at_us) for e in stops}
            yield {
                "file": path.name,
                "method": report.method,
                "reference": len(old),
                "stops": len(stops),
                "matched": len(old & new),
                "new": len(new - old),
                "lost": len(old - new),
                "low": sum(bool(e.gas and e.gas.state == "low") for e in stops),
                "recovery": sum(bool(e.gas and e.gas.recovery) for e in stops),
                "plateau": sum(e.plateau for e in stops),
                "partial": sum(e.partial for e in stops),
                "reverse": sum(e.kind == "reverse" for e in events),
                "throttle": sum(e.kind == "throttle" for e in events),
                "events": len(events),
                "passages": len({e.passage for e in events}),
            }


if __name__ == "__main__":
    data = list(rows(ROOT / "build/response-audit"))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(data[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
