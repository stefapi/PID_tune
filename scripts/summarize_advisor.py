"""Summarize validation cards from a pid-tune --advisor JSON batch on stdin."""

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


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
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
