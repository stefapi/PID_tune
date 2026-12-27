"""Reproduce the 1.0-C observed conditions and refusals on the development corpus."""

import csv
import json
import sys
from contextlib import closing

from qualify_beta import ROOT, corpus

from pid_tune import advisor
from pid_tune.importer import Library


def audit(cache):
    with closing(Library(cache)) as library:
        for path in corpus():
            file = library.import_file(path)
            for raw in file["sessions"]:
                if not raw.get("arrow"):
                    continue
                session = dict(raw, file=file["file"], sha256=file["sha256"])
                result = advisor.analyze_session(cache, session)
                json.dumps(result, allow_nan=False)
                if result["excluded_events"]:
                    raise ValueError("Cache avec exclusions personnelles")
                f = result["plan"]["advanced"]
                prefix = [path.name, session["index"]]
                if f["reason"]:
                    yield [*prefix, "", "", f["reason"], "", "", ""]
                for r in f["rows"]:
                    if r["proposal"] is not None:
                        raise ValueError("Proposition non qualifiée")
                    yield [
                        *prefix,
                        r["family"],
                        r["axis"] or "all",
                        r["reason"],
                        r.get("threshold_percent"),
                        r.get("target_rpm"),
                        " | ".join(
                            f"{m['key']}={m['value']:.3f} {m['unit']} ({m['count']})"
                            for m in r["measures"]
                        ),
                    ]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "file",
            "session",
            "family",
            "axis",
            "reason",
            "breakpoint_percent",
            "target_rpm",
            "observations",
        ]
    )
    writer.writerows(audit(ROOT / "build/advanced-10c"))
