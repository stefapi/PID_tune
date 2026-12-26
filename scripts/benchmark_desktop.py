"""Linux desktop acceptance measurements with an empty application cache."""

import json
import platform
import resource
import tempfile
import tracemalloc
from pathlib import Path
from time import perf_counter, sleep

from PySide6.QtCore import QEventLoop, qVersion
from PySide6.QtWidgets import QApplication

from pid_tune import __version__
from pid_tune.desktop.configuration import ConfigurationDialog
from pid_tune.desktop.window import Window
from pid_tune.desktop.witnesses import WitnessDialog
from pid_tune.storage.profiles import live_flights


def elapsed(start):
    return round((perf_counter() - start) * 1000, 2)


def rendered(widget):
    assert not widget.grab().isNull()


def wait(done):
    deadline = perf_counter() + 90
    while not done():
        if perf_counter() > deadline:
            raise TimeoutError("Qt worker")
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.WaitForMoreEvents, 10)
        sleep(0.002)


def p95(widget, action):
    samples = []
    for i in range(50):
        start = perf_counter()
        action(i)
        rendered(widget)
        samples.append(elapsed(start))
    return sorted(samples)[47]


def measure(cache):
    paths = sorted(
        (Path(__file__).resolve().parents[1] / "data/blackbox/chirp").glob("*.bbl")
    )
    largest = max(paths, key=lambda p: p.stat().st_size)
    assert len(paths) == 7
    w = Window(cache)
    w.show()
    QApplication.processEvents()
    result = {
        "version": __version__,
        "python": platform.python_version(),
        "qt": qVersion(),
        "platform": QApplication.platformName(),
        "file": largest.name,
        "bytes": largest.stat().st_size,
    }
    start = perf_counter()
    w.load([largest])
    wait(w.preview.isVisible)
    rendered(w.preview)
    result["header_ms"] = elapsed(start)
    wait(lambda: w.worker is None)
    d = w.dashboard
    d.start()
    wait(lambda: "events" in d.results)
    d.open(2, 1)
    rendered(w)
    assert w.events_panel.rows
    result["events_ms"] = elapsed(start)
    d.cancel()
    wait(lambda: d.worker is None)
    ex = w.explorer
    w.tabs.setCurrentWidget(ex)
    rendered(w)
    data = ex.plot.traces
    begin = int(data.x[0])
    duration = int(data.x[-1]) + 1 - begin
    result["zoom_p95_ms"] = p95(
        w, lambda i: ex.plot.set_range(begin, begin + duration // (1 + i % 10))
    )
    for fraction in (10, 1):
        tracemalloc.start()
        count = data.export(
            cache / "test.csv", begin, begin + duration // fraction, lambda: False
        )
        result[f"csv_{count}_python_bytes"] = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
    w.close()
    with tempfile.TemporaryDirectory() as fresh:
        w = Window(Path(fresh))
        w.show()
        start = perf_counter()
        w.load(paths)
        wait(w.preview.isVisible)
        rendered(w.preview)
        result["batch_header_ms"] = elapsed(start)
        wait(lambda: w.worker is None)
        assert len(w.entries) == 7 and all(s.get("frames") for s in w.entries)
        result["batch_ms"] = elapsed(start)
        result["peak_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        w.tabs.setCurrentWidget(w.events_panel)
        start = perf_counter()
        flights = live_flights(w.cache, w.entries[:4])
        diff = ConfigurationDialog(w, flights, flights[0])
        diff.show()
        rendered(diff)
        assert diff.rows
        result["diff_ms"] = elapsed(start)
        diff.close()
        v = w.events_panel
        v.scan.click()
        wait(lambda: v.worker is None)
        event = next(e for e in v.rows if e.anchor == 396786)
        dialog = WitnessDialog(w, w.cache, w.entries[0], event, [w.entries[4]])
        dialog.show()
        wait(lambda: dialog.worker is None)
        dialog.sessions.item(0).setSelected(True)
        wait(lambda: dialog.worker is None)
        dialog.confirm.setChecked(True)
        dialog.strict.setChecked(True)
        assert len(dialog.rows) == 3
        rendered(dialog)
        result["witness_p95_ms"] = p95(
            dialog, lambda i: dialog.grid.selectRow((i + 1) % 3)
        )
        dialog.close()
        w.close()
    with tempfile.TemporaryDirectory() as fresh:
        w = Window(Path(fresh))
        w.show()
        w.load([largest])
        wait(w.preview.isVisible)
        deadline = perf_counter() + 0.5
        wait(lambda: perf_counter() >= deadline)
        start = perf_counter()
        w.cancel()
        rendered(w)
        result["cancel_visible_ms"] = elapsed(start)
        wait(lambda: w.worker is None)
        result["cancel_ms"] = elapsed(start)
        assert w.report["status"] == "cancelled"
        w.close()
    return result


if __name__ == "__main__":
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory() as cache:
        print(json.dumps(measure(Path(cache)), indent=2))
