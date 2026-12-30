"""Replay the nine reference flights in Qt, checking native CSVs and reporting latency."""

import argparse
import csv
import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np
import pyarrow as pa
from PySide6.QtCore import qVersion
from PySide6.QtWidgets import QApplication

from pid_tune import __version__
from pid_tune.desktop.explorer import PRESETS, Explorer

ROOT = Path(__file__).resolve().parents[1]


def memory():
    """Linux resident and high-water sizes, including Qt, Arrow and Python."""
    if sys.platform != "linux":
        return {}
    status = Path("/proc/self/status")
    if not status.exists():
        return {}
    return {
        key: round(int(value.split()[0]) / 1024, 1)
        for line in status.read_text().splitlines()
        for key, _, value in [line.partition(":")]
        if key in ("VmRSS", "VmHWM")
    }


def check_csv(path: Path, arrow: str, start: int, end: int, channels: dict, count: int):
    with path.open(encoding="utf-8", newline="") as stream:
        header, *rows = csv.reader(stream)
    # Independent reference, unprojected Arrow batches outside the measured render.
    with pa.memory_map(arrow, "r") as source:
        table = pa.ipc.open_file(source).read_all()
        times = table.column("time").to_numpy()
        indices = np.flatnonzero((times >= start) & (times < end))
        assert count == len(rows) == len(indices) > 0
        np.testing.assert_array_equal([int(row[0]) for row in rows], times[indices])
        np.testing.assert_array_equal(
            [int(row[1]) for row in rows], times[indices] - times[0]
        )
        assert len(header) == len(channels) + 2
        for i, (name, channel) in enumerate(channels.items(), 2):
            assert header[i] == f"{name} [{channel.unit}]"
            if name in table.column_names:
                values = table.column(name).take(indices).to_pylist()
                for row, value in zip(rows, values, strict=True):
                    if value is None:
                        assert row[i] == ""
                    else:
                        assert float(row[i]) == float(value)


def measure(ex: Explorer, session: dict, directory: Path, checks: list) -> dict:
    plot = ex.plot

    def render(action):
        start = perf_counter()
        action()
        assert plot.traces is not None and not plot.grab().isNull()
        return round((perf_counter() - start) * 1000, 2)

    ex.view.setCurrentIndex(0)
    ex.axis.setCurrentIndex(0)
    opening = render(lambda: ex.bind(session))
    axis = render(lambda: ex.axis.setCurrentIndex(1))
    views = {}
    for i in [1, 3, 4, 5, 6, 2]:
        views[PRESETS[i]] = render(lambda i=i: ex.view.setCurrentIndex(i))
    data = plot.traces
    assert data is not None and data.by_time
    assert "motor[0]" in data.channels
    center = len(data.x) // 2
    zoom = render(lambda: ex.show_frames(center // 2, center + center // 2))
    pan = render(lambda: ex.show_frames(center // 2 + 100, center + center // 2 + 100))
    start = (
        198158000
        if session["file"] == "20250907_aosmini_00.bbl"
        else int(data.x[center])
    )
    closeup = render(lambda: plot.set_range(start, start + 300000))
    plot.pins = [plot.sample(100), plot.sample(400)]
    ref = ex.reference()
    ex.view.setCurrentIndex(0)
    ex.restore(ref)
    assert ex.reference() == ref
    path = directory / (session["file"] + ".csv")
    assert plot.traces is not None
    count = plot.traces.export(path, plot.start, plot.end)
    checks.append(
        (path, session["arrow"], plot.start, plot.end, plot.traces.channels, count)
    )
    if session["file"] == "20250907_aosmini_00.bbl":
        assert count == 601
    return {
        "file": session["file"],
        "frames": len(data.x),
        "csv_rows": count,
        "opening_ms": opening,
        "axis_ms": axis,
        "views": views,
        "zoom_ms": zoom,
        "pan_ms": pan,
        "closeup_ms": closeup,
        "memory_mib": memory(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache", type=Path, default=ROOT / "build/qualification/cache"
    )
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without -O to enable integrity checks")
    expected = json.loads((ROOT / "tests/viewer.json").read_text())
    corpus = ROOT / "data/blackbox"
    logs = [
        corpus / k if (corpus / k).is_file() else corpus / "chirp" / k for k in expected
    ]
    cache = args.cache.resolve()
    raw = subprocess.check_output(
        [sys.executable, "-m", "pid_tune", "--cache", str(cache), *map(str, logs)]
    )
    report = json.loads(raw)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication([])
    app.setStyle("Fusion")
    results = []
    checks = []
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        ex = Explorer(directory)
        ex.resize(1080, 620)
        ex.show()
        app.processEvents()
        for file in report["files"]:
            (s,) = [row for row in file["sessions"] if row.get("frames")]
            name = file["file"]
            assert (
                file["sha256"] == expected[name]["source"]
                and s["frames"] == expected[name]["frames"]
            )
            session = dict(
                s, arrow=str(cache / s["arrow"]), file=name, sha256=file["sha256"]
            )
            results.append(measure(ex, session, directory, checks))
        footprint = memory()
        ex.close()
        for check in checks:
            check_csv(*check)
    assert len(results) == len(expected)
    if footprint:
        footprint["VmHWM"] = max(
            footprint["VmHWM"], *(row["memory_mib"]["VmHWM"] for row in results)
        )
    summary = {
        key: round(median(r[key] for r in results), 2)
        for key in results[0]
        if key.endswith("_ms")
    }
    summary["motors_ms"] = median(r["views"]["Motors"] for r in results)
    print(
        json.dumps(
            {
                "version": __version__,
                "cpu": platform.machine(),
                "window": [1080, 620],
                "python": platform.python_version(),
                "qt": qVersion(),
                "numpy": np.__version__,
                "arrow": pa.__version__,
                "os": platform.system(),
                "platform": app.platformName(),
                "medians": summary,
                "memory_mib": footprint,
                "sessions": results,
            },
            indent=2,
            ensure_ascii=True,
        )
    )


if __name__ == "__main__":
    main()
