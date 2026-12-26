"""Reproduce the 0.8-C two-, three- and four-flight comparison on the local corpus."""

import csv
import sys
from contextlib import closing
from pathlib import Path

import numpy as np

from pid_tune.analysis.multiflight import Selection, compare, delta
from pid_tune.blackbox.settings import AXES
from pid_tune.importer import Library

ROOT = Path(__file__).resolve().parents[1]


def rows(cache):
    picks = []
    with closing(Library(cache)) as library:
        for name in (
            "20250907_aosmini_00.bbl",
            "20250918_aosmini_00.bbl",
            "20250918_aosmini_01.bbl",
            "20250907_apex5_00.bbl",
        ):
            f = library.import_file(ROOT / "data/blackbox/chirp" / name)
            s = dict(f["sessions"][0], file=name, sha256=f["sha256"])
            picks.append(Selection(s, 0, s["last_us"] - s["first_us"] + 1))
    for count in (2, 3, 4):
        for i, axis in enumerate(AXES):
            c = compare(cache, picks[:count], i)
            a = c.results[0]
            for pick, r in zip(picks[:count], c.results, strict=True):
                yield {
                    "profile": c.method,
                    "sessions": count,
                    "axis": axis,
                    "file": pick.session["file"],
                    "gas_bins_10pct": " ".join(map(str, c.gas)),
                    "windows_per_bin": " ".join(map(str, r.class_counts)),
                    "seconds": r.metrics.duration_us / 1e6,
                    "band_low": c.edges[0],
                    "band_high": c.edges[-1],
                    "gyro_rms": round(r.band_rms, 6),
                    "delta_db": round(delta(a.band_db, r.band_db, False)[0], 6),
                    "error_rms": round(r.metrics.rms, 6),
                    "error_p95": round(r.metrics.p95_abs, 6),
                    "welch_windows": len(r.response.spectrum.starts),
                    "shared_bins": np.isfinite(c.transfer[0]).sum(),
                    "step": r.response.refusal or "qualified",
                }


if __name__ == "__main__":
    data = list(rows(ROOT / "build/response-audit"))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(data[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
