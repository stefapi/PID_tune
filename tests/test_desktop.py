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
