"""Reproduce experimental coverage and counts on the local Blackbox corpus."""

import csv
import sys
from contextlib import closing
from pathlib import Path

from pid_tune.analysis.diagnostics import PROFILE, analyze_session
from pid_tune.importer import Library

ROOT = Path(__file__).resolve().parents[1]


def rows(cache):
    with closing(Library(cache)) as library:
        files = sorted((ROOT / "data/blackbox/chirp").glob("*.bbl"))
        for path in [
            *files,
            ROOT / "data/blackbox/good_tune.bbl",
            ROOT / "data/blackbox/stock_tune.bfl",
        ]:
            for s in library.import_file(path)["sessions"]:
                if s["status"] == "empty":
                    continue
                report = analyze_session(cache, s)
                for (family, axis), coverage in report.coverage.items():
                    cards = [
                        c for c in report.cards if c.family == family and c.axis == axis
                    ]
                    yield {
                        "file": path.name,
                        "session": s["index"],
                        "profile": PROFILE,
                        "family": family,
                        "axis": axis,
                        "coverage": coverage,
                        "cards": len(cards),
                        "findings": " | ".join(
                            f"{c.rule}/{c.regime} {c.count}/{c.eligible}" for c in cards
                        ),
                    }


if __name__ == "__main__":
    data = list(rows(ROOT / "build/response-audit"))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(data[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
