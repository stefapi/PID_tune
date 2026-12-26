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
