"""Summarize locally recorded pilot exercises without disclosing free text."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median


def summarize(directory: Path) -> dict:
    groups = defaultdict(list)
    skipped = 0
    for path in sorted(directory.glob("*.json")):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
            elapsed = row["elapsed_ms"]
            proof = row["proof_ms"]
            outcome = row["outcome"]
            if not (
                row["schema"] == 1
                and isinstance(row["version"], str)
                and isinstance(row["platform"], str)
                and type(row["exercise"]) is int
                and 1 <= row["exercise"] <= 4
                and type(row["guide_seen"]) is bool
                and type(elapsed) is int
                and elapsed >= 0
                and outcome in ("no_proof", "correct", "error", "uncertain")
                and (
                    proof is None
                    if outcome == "no_proof"
                    else type(proof) is int and proof == elapsed
                )
            ):
                raise ValueError
            key = row["version"], row["platform"], row["exercise"], row["guide_seen"]
            groups[key].append((outcome, proof))
        except ValueError, TypeError, KeyError, OSError:
            skipped += 1
    results = []
    for (version, platform, exercise, seen), rows in sorted(groups.items()):
        counts = Counter(state for state, _ in rows)
        times = [t for _, t in rows if t is not None]
        results.append(
            {
                "version": version,
                "platform": platform,
                "exercise": exercise,
                "guide_seen": seen,
                "attempts": len(rows),
                "no_proof": counts["no_proof"],
                "correct": counts["correct"],
                "error": counts["error"],
                "uncertain": counts["uncertain"],
                "median_reported_proof_ms": median(times) if times else None,
            }
        )
    return {"skipped": skipped, "groups": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    if not args.directory.is_dir():
        parser.error("Dossier de relevés introuvable")
    print(json.dumps(summarize(args.directory), indent=2))
