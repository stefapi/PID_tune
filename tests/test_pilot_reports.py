"""Synthetic observer records only. No human trial data."""

import json
from pathlib import Path
from runpy import run_path


def test_pilot_report_groups(tmp_path):
    summarize = run_path(
        str(Path(__file__).parents[1] / "scripts/summarize_pilots.py")
    )["summarize"]
    assert summarize(tmp_path) == {"groups": [], "skipped": 0}
    for i, (state, proof, seen) in enumerate(
        [
            ("correct", 1000, False),
            ("error", 3000, False),
            ("no_proof", None, False),
            ("no_proof", None, True),
            ("correct", None, False),
        ]
    ):
        row = {
            "version": "test",
            "schema": 1,
            "platform": "linux",
            "exercise": 2,
            "outcome": state,
            "proof_ms": proof,
            "elapsed_ms": proof or 8000,
            "guide_seen": seen,
            "observation": "confidentiel",
        }
        (tmp_path / f"{i}.json").write_text(json.dumps(row))
    (tmp_path / "invalid.json").write_text("{")
    report = summarize(tmp_path)
    assert report["skipped"] == 2
    alone, helped = report["groups"]
    assert alone["median_reported_proof_ms"] == 2000
    assert alone["attempts"] == 3 and alone["error"] == alone["no_proof"] == 1
    assert helped["median_reported_proof_ms"] is None
    assert "confidentiel" not in json.dumps(report)
