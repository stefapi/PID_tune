"""Reproduce the LPF envelopes and representative peak checks over the corpus."""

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
                    raise ValueError("Cache contains personal exclusions")
                f = result["plan"]["filters"]
                prefix = [path.name, session["index"]]
                if f["reason"]:
                    yield [*prefix, "", "", f["reason"], *([""] * 8)]
                for r in f["stages"]:
                    sim = r["simulation"] or {}
                    yield [
                        *prefix,
                        r["stage"],
                        "all",
                        r["reason"],
                        r["rate_hz"],
                        r["current"],
                        sim.get("lower"),
                        sim.get("upper"),
                        sum(v["field"] is not None for v in r["replay"].values()),
                        "",
                        "",
                        "",
                    ]
                for r in f["notches"]:
                    for peak in r["peaks"] or [{}]:
                        yield [
                            *prefix,
                            r["stage"],
                            r["axis"],
                            r["reason"],
                            "",
                            "",
                            "",
                            "",
                            "",
                            peak.get("rule"),
                            peak.get("frequency_hz"),
                            peak.get("coverage"),
                        ]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "file",
            "session",
            "stage",
            "axis",
            "reason",
            "stage_hz",
            "current_hz",
            "model_min_hz",
            "model_max_hz",
            "input_axes",
            "track",
            "peak_hz",
            "coverage",
        ]
    )
    writer.writerows(audit(ROOT / "build/filters-10b"))
