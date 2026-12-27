"""Summarize validation cards from a pid-tune --advisor JSON batch on stdin."""

import argparse
import csv
import json
import sys


def rows(batch):
    for record in batch["files"]:
        for session in record.get("sessions", ()):
            if session["status"] not in ("partial", "decoded"):
                continue
            report = session["advisor"]
            for card in report["cards"]:
                yield (
                    record["file"],
                    session["index"],
                    report["profile"],
                    report["objective"],
                    card["rule_id"],
                    card["rule_version"],
                    card["scope"]["axis"],
                    card["scope"]["regime"],
                    card["status"],
                    card["reason"],
                    card["count"],
                    card["eligible"],
                    card["basis"],
                    len(card["evidence_ids"]),
                )


def inspections(batch):
    yield (
        "file",
        "session",
        "objective",
        "check",
        "status",
        "first",
        "prerequisites",
        "related",
    )
    for record in batch["files"]:
        for s in record.get("sessions", ()):
            if "advisor" not in s:
                continue
            report = s["advisor"]
            plan = report["plan"]
            for key in plan["order"]:
                check = plan["checks"][key]
                yield (
                    record["file"],
                    s["index"],
                    report["objective"],
                    key,
                    check["status"],
                    int(key == plan["first"]),
                    " ".join(check["blocked_by"]),
                    " ".join(check.get("related", ())),
                )


def witnesses(batch):
    yield (
        "file",
        "session",
        "source",
        "hit",
        "status",
        "rank",
        "witness",
        "distance",
        "counterexample",
    )
    for record in batch["files"]:
        for session in record.get("sessions", ()):
            if "advisor" not in session:
                continue
            for key, passage in session["advisor"]["passages"].items():
                row = (
                    record["file"],
                    session["index"],
                    key,
                    passage["hit"],
                    passage["witness_status"],
                )
                if not passage["witnesses"]:
                    yield (*row, None, None, None, None)
                for w in passage["witnesses"]:
                    yield (
                        *row,
                        w["rank"],
                        w["passage_id"],
                        round(w["distance"], 7),
                        w["counterexample"],
                    )


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--plan", action="store_true", help="list ordered inspections and dependencies"
    )
    group.add_argument(
        "--witnesses",
        action="store_true",
        help="list stop passages and their local controls",
    )
    args = parser.parse_args()
    if args.plan:
        writer.writerows(inspections(json.load(sys.stdin)))
        sys.exit(0)
    if args.witnesses:
        writer.writerows(witnesses(json.load(sys.stdin)))
        sys.exit(0)
    writer.writerow(
        [
            "file",
            "session",
            "profile",
            "objective",
            "rule",
            "revision",
            "axis",
            "regime",
            "status",
            "reason",
            "count",
            "eligible",
            "basis",
            "proofs",
        ]
    )
    writer.writerows(rows(json.load(sys.stdin)))
