"""Offscreen desktop tests. Run with the optional desktop extra."""

import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
widgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QEventLoop, QTimer

from pid_tune.desktop.window import Window


@pytest.fixture(scope="module")
def app():
    return widgets.QApplication.instance() or widgets.QApplication([])


def wait_import(window, paths):
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    window.loaded.connect(loop.quit)
    timer.start(15000)
    window.load(paths)
    loop.exec()
    window.loaded.disconnect(loop.quit)
    assert window.worker is None


def test_desktop_session_selection_and_export(app, tmp_path, monkeypatch):
    window = Window(tmp_path / "cache")
    window.show()
    assert window.welcome.isVisible()
    source = Path(__file__).resolve().parents[1] / "data/blackbox/chirp/8.bbl"
    flight = tmp_path / "vol été.bbl"
    with source.open("rb") as f:
        flight.write_bytes(f.read(15063) + b"E\xffEnd of log\x00")
    wait_import(window, [tmp_path / "absent.bbl", flight, flight])
    assert window.sessions.count() == 3
    assert window.sessions.currentRow() == 1 and window.tabs.isVisible()
    assert window.stats[2].text() == "256"
    assert window.settings.rowCount() == 50
    assert not window.overview.grab().isNull()
    window.sessions.setCurrentRow(0)
    assert not window.tabs.isVisible() and window.title.text() == "Erreur"
    window.sessions.setCurrentRow(2)
    assert window.title.text() == "Doublon"
    report = tmp_path / "rapport.json"
    monkeypatch.setattr(
        widgets.QFileDialog, "getSaveFileName", lambda *args: (str(report), "")
    )
    window.save.click()
    assert json.loads(report.read_text(encoding="utf-8")) == window.report
    wait_import(window, [flight])
    assert window.entries[0]["cached"]
    window.close()


def test_explorer_native_selection_and_session_change(app, tmp_path, monkeypatch):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    root = Path(__file__).resolve().parents[1]
    paths = []
    for src, size in [
        (root / "data/blackbox/chirp/8.bbl", 15063),
        (root / "good_tune.BBL", 10036),
    ]:
        path = tmp_path / src.name
        with src.open("rb") as f:
            path.write_bytes(f.read(size) + b"E\xffEnd of log\x00")
        paths.append(path)
    window = Window(tmp_path / "cache")
    window.show()
    wait_import(window, paths)
    explorer = window.explorer
    window.tabs.setCurrentWidget(explorer)
    app.processEvents()
    plot = explorer.plot
    assert "error[0]" in plot.traces.values
    assert not plot.grab().isNull()
    for x in (100, 360):
        QTest.mouseClick(plot, Qt.MouseButton.LeftButton, pos=QPoint(x, 100))
    a, b = plot.pins
    assert 0 <= a < b < 256
    explorer.between.click()
    assert plot.traces.interval(plot.start, plot.end) == (a, b + 1)
    explorer.view.setCurrentIndex(2)
    assert "motor[0]" in plot.traces.values
    assert plot.pins == [a, b] and plot.traces.interval(plot.start, plot.end) == (
        a,
        b + 1,
    )
    csv_path = tmp_path / "export.csv"
    monkeypatch.setattr(
        widgets.QMessageBox,
        "question",
        lambda *args: widgets.QMessageBox.StandardButton.Yes,
    )
    monkeypatch.setattr(
        widgets.QFileDialog, "getSaveFileName", lambda *args: (str(csv_path), "")
    )
    loop = QEventLoop()
    explorer.exported.connect(loop.quit)
    QTimer.singleShot(5000, loop.quit)
    explorer.csv.click()
    loop.exec()
    assert len(csv_path.read_text().splitlines()) == b - a + 2
    explorer.view.setCurrentIndex(0)
    window.sessions.setCurrentRow(1)
    assert plot.pins == []
    assert "setpoint[0]" in explorer.message.text()
    assert list(plot.traces.channels) == ["gyroADC[0]"]
    window.close()


def test_custom_view_survives_restart_with_missing_signal(app, tmp_path):
    from PySide6.QtCore import Qt

    from pid_tune.desktop.explorer import Explorer

    explorer = Explorer(tmp_path)
    explorer.session = {
        "fields": {
            "gyroADC[0]": {"unit": "deg/s", "raw_scale": "1"},
            "axisF[0]": {"unit": "raw", "raw_scale": "1"},
        },
        "capabilities": {"conversions": {}},
    }
    explorer.view.blockSignals(True)

    def accept():
        dialog = app.activeModalWidget()
        items = dialog.findChild(widgets.QListWidget)
        for i in range(items.count()):
            item = items.item(i)
            name = item.data(Qt.ItemDataRole.UserRole)
            item.setCheckState(
                Qt.CheckState.Checked if name == "axisF[0]" else Qt.CheckState.Unchecked
            )
        dialog.findChild(widgets.QDialogButtonBox).button(
            widgets.QDialogButtonBox.StandardButton.Ok
        ).click()

    QTimer.singleShot(0, accept)
    explorer.choose()
    assert explorer.custom == ["axisF[0]"]
    explorer.close()
    window = Window(tmp_path)
    window.show()
    log = tmp_path / "legacy.bbl"
    with (Path(__file__).resolve().parents[1] / "good_tune.BBL").open("rb") as f:
        log.write_bytes(f.read(10036) + b"E\xffEnd of log\x00")
    wait_import(window, [log])
    window.tabs.setCurrentWidget(window.explorer)
    window.explorer.view.setCurrentIndex(6)
    assert window.explorer.custom == ["axisF[0]"]
    assert "axisF[0]" in window.explorer.message.text()
    assert not window.explorer.csv.isEnabled()
    window.close()


def test_model_lifecycle_styles_and_incomplete_log(app, tmp_path, monkeypatch):
    from pid_tune.desktop.explorer import Explorer
    from pid_tune.desktop.views import Track

    root = Path(__file__).resolve().parents[1]
    paths = []
    for src, size in [
        (root / "data/blackbox/chirp/8.bbl", 15063),
        (root / "good_tune.BBL", 10036),
    ]:
        path = tmp_path / src.name
        with src.open("rb") as f:
            path.write_bytes(f.read(size) + b"E\xffEnd of log\x00")
        paths.append(path)
    cache = tmp_path / "cache"
    window = Window(cache)
    window.show()
    wait_import(window, paths)
    ex = window.explorer
    window.tabs.setCurrentWidget(ex)
    app.processEvents()
    ex.plot.pins = [3, 22]
    ex.pin_range()
    monkeypatch.setattr(
        widgets.QInputDialog, "getText", lambda *a, **kw: ("Réglage / A", True)
    )
    ex.save_action.trigger()
    assert ex.view.currentData() == "Réglage / A"
    ex.change_model("save", "B")
    ex.change_model("rename", "réglage / a")
    assert ex.view.currentData() == "B"
    ex.change_model("rename", "Courbes")

    def edit():
        d = app.activeModalWidget()
        d.set_color("#112233")
        d.manual.setChecked(True)
        d.low.setValue(20)
        d.high.setValue(10)
        d.accept()
        assert d.isVisible()
        d.low.setValue(-10)
        d.separate.setChecked(True)
        d.items.setCurrentRow(2)
        d.hidden.setChecked(True)
        d.items.insertItem(0, d.items.takeItem(1))
        d.accept()

    QTimer.singleShot(0, edit)
    ex.choose()
    assert ex.selection() == ["gyroADC[0]", "setpoint[0]"]
    assert ex.views["Courbes"][1] == Track(
        "setpoint[0]", "#112233", False, True, -10, 10
    )
    assert ex.views["Réglage / A"][0].low is None
    assert ex.plot.pins == [3, 22]
    assert not ex.plot.grab().isNull()
    assert ex.plot.traces.interval(ex.plot.start, ex.plot.end) == (3, 23)
    window.sessions.setCurrentRow(1)
    assert "setpoint[0]" in ex.message.text()
    assert list(ex.plot.traces.channels) == ["gyroADC[0]"]
    assert ex.plot.styles["gyroADC[0]"].color == ex.views["Courbes"][0].color
    window.close()
    reopened = Explorer(cache)
    assert reopened.views == ex.views
    reopened.view.setCurrentIndex(reopened.view.findData("Courbes"))
    reopened.change_model("delete")
    assert set(Explorer(cache).views) == {"", "Réglage / A"}
    reopened.close()


@pytest.mark.skipif(not os.getenv("PIDCORE_CORPUS"), reason="requires local logs")
def test_aos_mini_model_and_native_csv(app, tmp_path):
    import csv
    from contextlib import closing
    from time import perf_counter

    import numpy as np
    import pyarrow as pa

    from pid_tune import importer
    from pid_tune.desktop.explorer import Explorer

    source = (
        Path(__file__).resolve().parents[1]
        / "data/blackbox/chirp/20250907_aosmini_00.bbl"
    )
    with closing(importer.Library(tmp_path, None)) as lib:
        report = lib.import_file(source)
        (session,) = report["sessions"]
        session = dict(session, file=source.name, sha256=report["sha256"])
    ex = Explorer(tmp_path)
    ex.resize(1080, 620)
    ex.bind(session)
    ex.show()
    app.processEvents()
    ex.begin.setValue(198.158)
    ex.span.setValue(300)
    ex.apply.click()
    plot = ex.plot
    plot.pins = [plot.sample(100), plot.sample(400)]
    pins = plot.pins.copy()
    start = perf_counter()
    ex.view.setCurrentIndex(2)
    assert not plot.grab().isNull()
    elapsed = perf_counter() - start
    ex.change_model("save", "Moteurs AOS")
    data = plot.traces
    assert plot.pins == pins and pins[1] > pins[0]
    assert (plot.start, plot.end) == (198158000, 198458000)
    assert data.export(tmp_path / "aos.csv", plot.start, plot.end) == 601
    with (tmp_path / "aos.csv").open(encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert len(rows) == 602
    assert [rows[i][0] for i in (1, -1)] == ["198158323", "198457950"]
    with pa.memory_map(str(tmp_path / session["arrow"]), "r") as arrow:
        table = pa.ipc.open_file(arrow).read_all()
        times = table.column("time").to_numpy()
        mask = (times >= 198158000) & (times < 198458000)
        for i, k in enumerate(data.channels, 2):
            if k in table.column_names:
                np.testing.assert_array_equal(
                    [float(row[i]) for row in rows[1:]],
                    table.column(k).to_numpy()[mask],
                )
    footprint = data.time.nbytes + sum(arr.nbytes for arr in data.values.values())
    print(
        f"AOS Mini {len(data.channels)} channels: {elapsed * 1000:.1f} ms, {footprint / 2**20:.1f} MiB in arrays"
    )
    reference = ex.reference()
    segments = session["flight_segments"]
    ex.show_frames(segments[0]["start"], segments[0]["end"])
    ex.step_segment(1)
    assert ex.strip.selection == (segments[1]["start"], segments[1]["end"])
    ex.step_segment(-1)
    assert ex.strip.selection == (segments[0]["start"], segments[0]["end"])
    ex.restore(reference)
    assert ex.reference() == reference
    ex.remember()
    ex.close()
    reopened = Explorer(tmp_path)
    reopened.bind(session)
    reopened.show()
    assert reopened.views["Moteurs AOS"] == ex.views["Moteurs AOS"]
    assert reopened.reference() == reference
    reopened.close()


def test_segment_navigation_reference_and_restart(app, tmp_path):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    root = Path(__file__).resolve().parents[1]
    paths = []
    for src, size in [
        (root / "data/blackbox/chirp/8.bbl", 15063),
        (root / "good_tune.BBL", 10036),
    ]:
        path = tmp_path / src.name
        with src.open("rb") as f:
            path.write_bytes(f.read(size) + b"E\xffEnd of log\x00")
        paths.append(path)
    cache = tmp_path / "cache"
    window = Window(cache)
    window.show()
    wait_import(window, paths)
    ex = window.explorer
    QTest.mouseClick(window.overview, Qt.MouseButton.LeftButton, pos=QPoint(1, 12))
    assert window.tabs.currentWidget() == ex
    segment = ex.session["flight_segments"][0]
    assert ex.strip.selection == (segment["start"], segment["end"])
    ex.show_frames(20, 35)
    window.tabs.setCurrentWidget(window.segments)
    window.segments.cellActivated.emit(0, 1)
    assert ex.strip.selection == (segment["start"], segment["end"])
    assert window.tabs.currentWidget() == ex
    QTest.mousePress(ex.strip, Qt.MouseButton.LeftButton, pos=QPoint(200, 10))
    QTest.mouseRelease(ex.strip, Qt.MouseButton.LeftButton, pos=QPoint(30, 10))
    assert (
        ex.strip.selection
        == window.overview.selection
        == (ex.strip.frame(30), ex.strip.frame(200) + 1)
    )
    ex.axis.setCurrentIndex(1)
    ex.change_model("save", "Essai")
    ex.plot.pins = [20, 32]
    ex.pin_range()
    assert "B − A" in ex.readout.toolTip()
    ex.copy_reference()
    copied = app.clipboard().text()
    assert json.loads(copied)["file"] == paths[0].name
    ex.change_model("delete")
    ex.plot.reset()
    ex.restore(copied)
    assert ex.view.currentText() == "Référence"
    assert ex.plot.pins == [20, 32]
    assert ex.strip.selection == (20, 33)
    window.sessions.setCurrentRow(1)
    ex.restore(copied)
    assert "incompatible" in ex.message.text()
    assert not ex.plot.pins
    ex.view.setCurrentIndex(2)
    window.sessions.setCurrentRow(0)
    assert ex.strip.selection == (20, 33)
    assert "gyroADC[1]" in ex.plot.traces.channels
    window.close()
    renamed = paths[0].rename(tmp_path / "vol renommé.bbl")
    window = Window(cache)
    window.show()
    wait_import(window, [renamed])
    ex = window.explorer
    window.tabs.setCurrentWidget(ex)
    assert ex.strip.selection == (20, 33)
    assert ex.plot.pins == [20, 32]
    assert ex.axis.currentIndex() == 1
    assert "gyroADC[1]" in ex.plot.traces.channels
    assert not ex.plot.grab().isNull()
    window.close()


def test_navigation_during_second_import(app, tmp_path, monkeypatch):
    from threading import Event

    from pid_tune.desktop.details import Coverage
    from pid_tune.desktop.window import ImportThread

    path = tmp_path / "first.bbl"
    source = Path(__file__).resolve().parents[1] / "data/blackbox/chirp/8.bbl"
    with source.open("rb") as f:
        path.write_bytes(f.read(15063) + b"E\xffEnd of log\x00")
    window = Window(tmp_path / "cache")
    window.show()
    wait_import(window, [path])
    ex = window.explorer
    window.tabs.setCurrentWidget(ex)
    entered, release = Event(), Event()
    original = ImportThread.run

    def delayed(thread):
        entered.set()
        release.wait(5)
        original(thread)

    monkeypatch.setattr(ImportThread, "run", delayed)
    loop = QEventLoop()
    window.loaded.connect(loop.quit)
    window.load([path])
    try:
        assert entered.wait(2)
        ex.view.setCurrentIndex(2)
        ex.show_frames(5, 42)
        assert window.worker.isRunning() and ex.strip.selection == (5, 42)
        data = ex.plot.traces
        dialog = Coverage(ex, data, ex.plot.start, ex.plot.end)
        assert "37 / 37" in dialog.info.text() and "Hz" in dialog.info.text()
        dialog.close()
        assert not ex.plot.grab().isNull()
    finally:
        release.set()
        QTimer.singleShot(5000, loop.quit)
        loop.exec()
    assert window.worker is None and ex.strip.selection == (5, 42)
    assert ex.view.currentIndex() == 2
    window.close()
