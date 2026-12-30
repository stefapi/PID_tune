"""Replay both the historical bench and the production masks on the same sessions."""

import csv
import runpy
import sys
from contextlib import closing
from pathlib import Path

import numpy as np
import pyarrow as pa

from pid_tune.analysis.chirp import analyze_session, combine
from pid_tune.analysis.confrontation import compare, prepare
from pid_tune.importer import Library

ROOT = Path(__file__).resolve().parents[1]


def replay(path, arrow):
    # The archived script consumes the raw, high-resolution decoder layout.
    names = [
        "time",
        "flightModeFlags",
        *(
            f"{field}[{i}]"
            for field in ("setpoint", "gyroADC", "axisF", "axisP", "axisI", "debug")
            for i in range(3)
        ),
        "setpoint[3]",
    ]
    with pa.memory_map(str(arrow), "r") as source:
        table = pa.ipc.open_file(source).read_all()
        x = np.column_stack([table[k].to_numpy() for k in names])
    x[:, 1] = np.nan_to_num(x[:, 1])
    for col in (2, 3, 4, 5, 6, 7, 20):
        x[:, col] = np.rint(x[:, col] * 10)
    analyze = runpy.run_path(str(ROOT / "scripts/vols_chirp.py"))["analyze"]
    return {(r[1], r[5]): r for r in analyze(path, x)}


def rows(cache):
    with (ROOT / "data/reference/vols_chirp.csv").open() as f:
        original = list(csv.reader(f))[1:]
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            record = library.import_file(path)
            s = record["sessions"][0]
            s.update(file=path.name, sha256=record["sha256"])
            historic = replay(path, cache / s["arrow"])
            sweeps = analyze_session(cache, s)
            free, contexts = prepare(cache, s, sweeps)
            for row in original:
                if row[0] != path.name:
                    continue
                axis, key = row[1], row[5]
                old = historic[axis, key]
                selected = [q for q in sweeps if q.axis == axis and not q.reason]
                ref = combine(selected)
                v = free[axis, key]
                result = compare(ref.curve, v, [contexts[q.first] for q in selected])
                yield {
                    "file": path.name,
                    "axis": axis,
                    "selection": key,
                    "same_bins": int(old[7]) == int(row[7]) and old[10] == row[10],
                    "old_windows": row[6],
                    "old_bins": row[7],
                    "old_error_pct": row[8],
                    "replay_windows": old[6],
                    "replay_bins": old[7],
                    "replay_error_pct": old[8],
                    "windows": v.windows,
                    "ff_weight": v.weight,
                    "ff_peak": v.conditions.f_peak,
                    "bins": len(result.frequency),
                    "common": int(result.common.sum()),
                    "used": int(np.isfinite(result.delta).sum()),
                    "median_pct": round(result.median_pct, 2)
                    if result.median_pct is not None
                    else None,
                    "status": result.blocker or "ok",
                    "common_hz": " ".join(
                        f"{f:.2f}" for f in result.frequency[result.common]
                    ),
                }


if __name__ == "__main__":
    data = list(rows(ROOT / "build/response-audit"))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(data[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
