"""Measure overlapping obstacles to numeric advice without changing any decision."""

import json
from collections import Counter
from contextlib import closing
from itertools import combinations

from qualify_beta import ROOT, corpus

from pid_tune import __version__, advisor
from pid_tune.advisor import gains
from pid_tune.advisor.rules import FIRMWARE
from pid_tune.analysis.configuration import compare
from pid_tune.importer import Library
from pid_tune.storage.profiles import Flight


def inspect_axis(report, axis):
    context = report["context"].get(axis, {})
    readings = context.get("gains", {}).get("readings", {})
    rows = [
        r
        for r in report["plan"]["gains"]["rows"]
        if r["axis"] == axis and r["reason"] not in ("inactive", "unknown_gain")
    ]
    counts = Counter(b.split("/")[0] for r in rows for b in r["blocked_by"])
    missing = [
        k
        for k in gains.GUARDS
        if k not in readings
        or not readings[k]["count"]
        or readings[k]["count"] != readings[k]["eligible"]
    ]
    return {
        "active": len(rows),
        "blocked": sum(bool(r["blocked_by"]) for r in rows),
        "blockers": dict(counts),
        "peaks": sorted({p["rule"] for p in context.get("peaks", [])}),
        "missing_guards": missing,
        "measures": {
            k: m["value"]
            for k, m in readings.items()
            if k in gains.GUARDS and k not in missing
        },
    }


def audit():
    flights = []
    sessions = []
    with closing(Library(ROOT / "build/readiness")) as library:
        for path in corpus():
            file = library.import_file(path)
            for raw in file["sessions"]:
                if not raw.get("arrow") or raw["family"] != FIRMWARE:
                    continue
                s = dict(raw, file=file["file"], sha256=file["sha256"])
                result = advisor.analyze_session(library.cache.path, s)
                if result["excluded_events"]:
                    raise ValueError("Cache contains personal exclusions")
                plan = result["plan"]
                flights.append(
                    Flight((s["sha256"], s["offset"]), s, None, None, None, 0)
                )
                sessions.append(
                    {
                        "file": path.name,
                        "session": s["index"],
                        "configuration": plan["gains"]["configuration"],
                        "proposals": len(plan["synthesis"]["proposals"]),
                        "axes": {a: inspect_axis(result, a) for a in gains.AXES},
                    }
                )
    pairs = []
    for i, j in combinations(range(len(flights)), 2):
        a, b = flights[i], flights[j]
        if all(
            a.log.get(k) and a.log[k] == b.log.get(k)
            for k in ("craft", "board", "firmware")
        ):
            changes = [
                d.key
                for d in compare(a, b)
                if d.group != "session" and d.status == "changed"
            ]
            pairs.append(
                {
                    "files": [sessions[t]["file"] for t in (i, j)],
                    "changed": changes,
                    "same_configuration": sessions[i]["configuration"]
                    == sessions[j]["configuration"],
                }
            )
    axes = [axis for s in sessions for axis in s["axes"].values()]
    return {
        "version": __version__,
        "firmware_family": FIRMWARE,
        "configurations": len({s["configuration"] for s in sessions}),
        "active": sum(a["active"] for a in axes),
        "blocked": sum(a["blocked"] for a in axes),
        "blockers": dict(sum((Counter(a["blockers"]) for a in axes), Counter())),
        "complete_axes": sum(not a["missing_guards"] for a in axes),
        "pairs": pairs,
        "sessions": sessions,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), allow_nan=False, indent=2))
