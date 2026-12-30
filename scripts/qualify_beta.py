"""Freeze the beta, replay development counts and score a separate adjudicated flight."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from contextlib import closing
from pathlib import Path

from build_desktop import fingerprint

from pid_tune import __version__, advisor
from pid_tune.advisor.rules import RULES
from pid_tune.analysis import diagnostics, events, review
from pid_tune.analysis.explorer import Traces
from pid_tune.blackbox.settings import AXES
from pid_tune.importer import Library

ROOT = Path(__file__).resolve().parents[1]


def lock_path(version):
    if "rc" in version and version != "1.0.0rc1":
        return ROOT / "scripts/release" / f"{version}-candidates.json"
    return (
        ROOT
        / "scripts/release"
        / ("rc-candidates.json" if "rc" in version else "beta-candidates.json")
    )


LOCK = lock_path(__version__)
CACHE = ROOT / "build/beta09d"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def corpus():
    return [
        *sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")),
        ROOT / "data/blackbox/good_tune.bbl",
        ROOT / "data/blackbox/stock_tune.bfl",
    ]


def manifest():
    return {
        "schema": 1,
        "version": __version__,
        "source": fingerprint(ROOT),
        "coverage": hashlib.sha256(
            (ROOT / "scripts/release/beta-coverage.csv")
            .read_bytes()
            .replace(b"\r\n", b"\n")
        ).hexdigest(),
        "protocol": hashlib.sha256(
            Path(__file__).read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest(),
        "development": {path.name: digest(path) for path in corpus()},
        "events": events.PROFILE,
        "diagnostics": diagnostics.PROFILE,
        "families": list(diagnostics.FAMILIES),
        "advisor": advisor.PROFILE,
        "rules": [
            {
                "id": r.rule_id,
                "version": r.version,
                "regime": r.regime,
                "minimum": r.minimum,
            }
            for r in RULES
        ],
        "qualified_directions": [],
        "gain_audit": hashlib.sha256(
            (ROOT / "scripts/release/gains-10a.csv")
            .read_bytes()
            .replace(b"\r\n", b"\n")
        ).hexdigest(),
        "filter_audit": hashlib.sha256(
            (ROOT / "scripts/release/filters-10b.csv")
            .read_bytes()
            .replace(b"\r\n", b"\n")
        ).hexdigest(),
        "advanced_audit": hashlib.sha256(
            (ROOT / "scripts/release/advanced-10c.csv")
            .read_bytes()
            .replace(b"\r\n", b"\n")
        ).hexdigest(),
        "advanced_profile": advisor.advanced.PROFILE,
        "filter_profile": advisor.filters.PROFILE,
        "synthesis_profile": advisor.synthesis.PROFILE,
        "gain_profile": advisor.gains.PROFILE,
        "gain_calibrations": [rule.revision for rule in advisor.gains.QUALIFIED],
    }


def verify():
    locked = json.loads(LOCK.read_text(encoding="utf-8"))
    if locked != manifest():
        raise ValueError(
            "Candidates, protocol or corpus differ from the frozen version."
        )
    return locked


def coverage(cache):
    # All event strata, including empty ones. Counts never imply a human label.
    if any(
        (cache / name).exists() for name in ("profiles.sqlite", "annotations.sqlite")
    ):
        raise ValueError("Personal caches cannot be used for this assessment")
    counts = Counter()
    for kind in ("stop", "reverse", "throttle"):
        for axis in ("gas",) if kind == "throttle" else AXES:
            for regime in ("low", "held", "variable", "unknown"):
                counts["event", kind, axis, regime, "candidate"] = 0
    with closing(Library(cache)) as library:
        for path in corpus():
            record = library.import_file(path)
            for raw in record["sessions"]:
                s = dict(raw, file=record["file"], sha256=record["sha256"])
                if s["status"] == "empty":
                    continue
                timeline = events.analyze_session(cache, s)
                for e in timeline.events:
                    counts[
                        "event",
                        e.kind,
                        e.axis,
                        e.gas.state if e.gas else "unknown",
                        "candidate",
                    ] += 1
                diag = diagnostics.analyze_session(cache, s, timeline=timeline)
                for card in diag.cards:
                    counts[
                        "diagnostic", card.family, card.axis, card.regime, card.rule
                    ] += 1
                report = advisor.analyze_session(cache, s, "preserve")
                if report["excluded_events"]:
                    raise ValueError("Cache contains personal exclusions")
                if report["plan"]["synthesis"]["proposals"] or any(
                    row["proposal"] for row in report["plan"]["gains"]["rows"]
                ):
                    raise ValueError("Unexpected proposal on the development corpus")
                for c in report["cards"]:
                    if c["direction"] is not None:
                        raise ValueError("Unverified direction")
                    counts[
                        "advisor",
                        c["rule_id"],
                        c["scope"]["axis"],
                        c["scope"]["regime"],
                        c["status"],
                    ] += 1
    return counts


def write_coverage(stream, counts):
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
        [
            "source",
            "family",
            "axis",
            "regime",
            "status_or_rule",
            "development_count",
            "independent_sessions",
            "precision",
            "recall",
            "wilson95_precision",
            "wilson95_recall",
        ]
    )
    for key, n in sorted(counts.items()):
        writer.writerow([*key, n, 0, "NA", "NA", "NA", "NA"])


def prepare_plan(locked, blank, time, documents, machine, tolerance, minimum):
    if blank["sha256"] in locked["development"].values():
        raise ValueError("Log belongs to the development corpus")
    if (
        not isinstance(machine, str)
        or not machine.strip()
        or type(minimum) not in (int, float)
        or not 0 < minimum <= 1
    ):
        raise ValueError(
            "A drone outside the calibration set and a minimum recall are required"
        )
    first, second, reference = [review.read(d, blank, time) for d in documents]
    if (
        len(documents) != 3
        or len({d["reviewer"].strip().casefold() for d in documents}) != 3
    ):
        raise ValueError("Two reviewers and a separate adjudicator are required")
    agreement = review.compare(first, second, tolerance)
    return {
        "freeze": locked["source"],
        "protocol": locked["protocol"],
        "machine": machine.strip(),
        "sha256": blank["sha256"],
        "offset": blank["offset"],
        "sections": len(blank["sections"]),
        "reviews_sha256": hashlib.sha256(
            json.dumps(documents, sort_keys=True).encode()
        ).hexdigest(),
        "tolerance_us": tolerance,
        "minimum_stop_recall": minimum,
        "target_stop_precision": 0.9,
        "agreement": agreement,
    }, reference


def evaluate(args, locked):
    with closing(Library(args.cache)) as library:
        record = library.import_file(args.source)
    s = next(
        (
            s
            for s in record["sessions"]
            if s["index"] == args.session and s.get("arrow")
        ),
        None,
    )
    if not s or not s["capabilities"]["clock_valid"]:
        raise ValueError("Invalid session or clock")
    time = Traces(args.cache / s["arrow"], s, []).time
    blank = review.template(record["sha256"], s, time)
    docs = [json.loads(path.read_text(encoding="utf-8")) for path in args.reviews]
    if args.command == "plan":
        plan, _ = prepare_plan(
            locked,
            blank,
            time,
            docs,
            args.held_out_machine,
            args.tolerance_us,
            args.minimum_recall,
        )
        write_once(args.plan, plan)
        return
    saved = json.loads(args.plan.read_text(encoding="utf-8"))
    plan, reference = prepare_plan(
        locked,
        blank,
        time,
        docs,
        saved["machine"],
        saved["tolerance_us"],
        saved["minimum_stop_recall"],
    )
    if saved != plan or digest(args.plan) != args.plan_sha256:
        raise ValueError("Plan or annotations changed since the freeze")
    timeline = events.analyze_session(args.cache, s)
    if timeline.missing or timeline.status not in ("ok", "empty"):
        raise ValueError("Required signals unavailable")
    predictions = review.predictions(timeline, blank["sections"])
    tolerance = plan["tolerance_us"]
    result = review.compare(reference, predictions, tolerance, scoring=True)
    result["by_family"] = {
        kind: review.compare(
            [m for m in reference if m.kind == kind],
            [m for m in predictions if m.kind == kind],
            tolerance,
            scoring=True,
        )["total"]
        for kind in ("stop", "reverse", "throttle")
    }
    result["negative_sections"] = len(blank["sections"]) - len(
        {m.segment for m in reference}
    )
    print(
        json.dumps(
            {
                "plan": plan,
                "plan_sha256": args.plan_sha256,
                "events": result,
                "qualified_directions": [],
            },
            indent=2,
        )
    )


def write_once(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(digest(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("freeze")
    commands.add_parser("check")
    commands.add_parser("coverage").add_argument("--cache", type=Path, default=CACHE)
    for name in ("plan", "score"):
        sub = commands.add_parser(name)
        sub.add_argument("source", type=Path)
        sub.add_argument("--session", type=int, default=1)
        sub.add_argument("--cache", type=Path, default=CACHE)
        sub.add_argument(
            "--reviews",
            type=Path,
            nargs=3,
            required=True,
            metavar=("A", "B", "ARBITRATION"),
        )
        sub.add_argument("--plan", type=Path, required=True)
        if name == "plan":
            sub.add_argument("--held-out-machine", required=True)
            sub.add_argument("--tolerance-us", type=int, required=True)
            sub.add_argument("--minimum-recall", type=float, required=True)
        else:
            sub.add_argument("--plan-sha256", required=True)
    args = parser.parse_args()
    if args.command == "freeze":
        write_once(LOCK, manifest())
        return
    locked = verify()
    if args.command == "check":
        print(locked["source"])
    elif args.command == "coverage":
        import sys

        write_coverage(sys.stdout, coverage(args.cache))
    else:
        evaluate(args, locked)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, OSError) as exc:
        raise SystemExit(str(exc)) from exc
