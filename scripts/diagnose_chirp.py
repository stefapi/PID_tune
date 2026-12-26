"""Reproduce the session-level CHIRP reference audit on the seven modern logs."""

import csv
import sys
from contextlib import closing
from pathlib import Path

import numpy as np

from pid_tune.analysis.chirp import analyze_session, combine
from pid_tune.blackbox.settings import AXES
from pid_tune.importer import Library

ROOT = Path(__file__).resolve().parents[1]


def rows(cache: Path):
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            for index, session in enumerate(library.import_file(path)["sessions"], 1):
                sweeps = analyze_session(cache, session)
                for axis in AXES:
                    selected = [s for s in sweeps if s.axis == axis and not s.reason]
                    ref = combine(selected)
                    curve = ref.curve if ref else None
                    shared = (
                        ref.disagreement[np.isfinite(ref.disagreement)]
                        if ref
                        else np.array([])
                    )
                    yield {
                        "file": path.name,
                        "session": index,
                        "axis": axis,
                        "measured_hz": session.get("measured_hz"),
                        "accepted": len(selected),
                        "refusals": "|".join(
                            s.reason
                            for s in sweeps
                            if s.axis in (axis, None) and s.reason
                        ),
                        "windows": "|".join(str(len(s.starts)) for s in selected),
                        "rejected_clock": sum(s.rejected for s in selected),
                        "common": len(shared),
                        "median_disagreement_pct": round(
                            float(np.median(shared)) * 100, 2
                        )
                        if len(shared)
                        else None,
                        "retained": np.isfinite(curve.transfer).sum() if curve else 0,
                        "delay_bins": np.isfinite(curve.delay_ms).sum() if curve else 0,
                        "bands_hz": "|".join(
                            f"{curve.frequency[a]:.2f}-{curve.frequency[b - 1]:.2f}"
                            for a, b in curve.bands
                        )
                        if curve
                        else "",
                        "plateau_db": round(curve.plateau_db, 3)
                        if curve and curve.plateau_db is not None
                        else None,
                        "cutoff_hz": round(curve.cutoff_hz, 2)
                        if curve and curve.cutoff_hz
                        else None,
                        "status": (curve.status or "ok") if curve else "unavailable",
                    }


if __name__ == "__main__":
    data = list(rows(ROOT / "build/response-audit"))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(data[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
