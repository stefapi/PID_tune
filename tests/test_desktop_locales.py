"""Exercise both desktop modes in each language, including small windows."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from pid_tune import i18n


@pytest.mark.parametrize("language", i18n.LANGUAGES)
def test_localized_desktop(tmp_path, language):
    pytest.importorskip("PySide6.QtWidgets")
    # Panel constants are translated when their modules are first imported.
    subprocess.run(
        [sys.executable, __file__, language, str(tmp_path)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        check=True,
        timeout=60,
    )


if __name__ == "__main__":
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication, QLabel

    from pid_tune.desktop.language import configure

    language = sys.argv[1]
    work = Path(sys.argv[2])
    app = QApplication([])
    app.setStyle("Fusion")
    configure(app, work, language)

    from pid_tune.desktop.guided_header import GuidedHelp
    from pid_tune.desktop.window import Window

    window = Window(work)
    window.resize(1024, 720)
    window.show()
    assert window.welcome.isVisible()
    source = Path(__file__).resolve().parents[1] / "data/blackbox/chirp/8.bbl"
    sample = work / "vol.bbl"
    with source.open("rb") as stream:
        sample.write_bytes(stream.read(15063) + b"E\xffEnd of log\x00")
    loop = QEventLoop()
    window.loaded.connect(loop.quit)
    QTimer.singleShot(15000, loop.quit)
    window.load([sample])
    loop.exec()
    assert window.tabs.isVisible() and window.explorer.session
    for page in window.sidebar.links:
        window.tabs.setCurrentWidget(page)
        app.processEvents()
        dialog = GuidedHelp(window)
        dialog.show()
        app.processEvents()
        for label in dialog.findChildren(QLabel, "welcomeText"):
            assert label.height() >= label.heightForWidth(label.width()), label.text()
        dialog.close()
    window.set_guided(False)
    for index in range(window.tabs.count()):
        window.tabs.setCurrentIndex(index)
        app.processEvents()
        assert not window.tabs.currentWidget().grab().isNull()
    events = window.events_panel
    window.tabs.setCurrentWidget(events)
    for width in (1440, 1024):
        window.resize(width, 800)
        app.processEvents()
        for box in events.filters:
            text = box.currentText()
            assert box.width() >= box.fontMetrics().horizontalAdvance(text), text
        for button in (events.similar, events.jump, window.save, window.mode_button):
            assert button.width() >= button.sizeHint().width(), button.text()
        grid = events.grid
        for col in range(grid.columnCount()):
            text = grid.horizontalHeaderItem(col).text()
            assert grid.columnWidth(
                col
            ) >= grid.horizontalHeader().fontMetrics().horizontalAdvance(text), text
    window.close()

    from types import SimpleNamespace
    from unittest.mock import patch

    from pid_tune.advisor.effects import Protocol
    from pid_tune.advisor.gains import GUARDS
    from pid_tune.advisor.personal import ROLES, Book
    from pid_tune.advisor.repeatability import review
    from pid_tune.advisor.uncertainty import pair_intervals
    from pid_tune.desktop.effects import Effects
    from pid_tune.desktop.repeatability import METRICS
    from pid_tune.desktop.uncertainty import Uncertainty

    entries = tuple(
        {
            "files": [{"sha": f"{role}-{i}-{j}"} for j in range(2)],
            "role": role,
            "value": 27,
            "results": {"roll": {"deltas": dict.fromkeys(GUARDS, i - 4.25)}},
        }
        for role in ROLES
        for i in range(8)
    )
    ref = SimpleNamespace(key=("ref", 0))
    book = Book("test", "rollPID.D", ("roll",), ref, entries, 0, frozenset(), 5)
    panel = Uncertainty()
    panel.resize(900, 340)
    estimates = pair_intervals(book, 27)
    rows = review(book, 27).rows
    panel.draw(estimates, rows, METRICS)
    panel.show()
    app.processEvents()
    grid = panel.grid
    assert "…" in grid.item(0, 4).text()
    assert (
        grid.horizontalHeader().height()
        >= 2 * grid.horizontalHeader().fontMetrics().height()
    )
    for col in range(grid.columnCount()):
        for line in grid.item(0, col).text().splitlines():
            assert grid.columnWidth(col) >= grid.fontMetrics().horizontalAdvance(line)
    for label in panel.findChildren(QLabel):
        assert label.height() >= label.heightForWidth(label.width())
    panel.close()

    with patch(
        "pid_tune.desktop.effects.protocol", return_value=Protocol((0.0,) * 4, False)
    ):
        effects = Effects(SimpleNamespace(cache=work, book=book), METRICS)
    effects.resize(930, 360)
    effects.draw(rows, estimates)
    effects.show()
    app.processEvents()
    assert effects.grid.item(0, 6).text() == "1"
    assert effects.grid.item(0, 7).text() == i18n.text("Within A/A variation")
    for label in effects.findChildren(QLabel):
        assert label.height() >= label.heightForWidth(label.width())
    assert effects.save.width() >= effects.save.sizeHint().width()
    effects.close()

    from pid_tune.analysis.trends import Summary
    from pid_tune.desktop.ranking import (
        CalibrationRanking,
        FlightRanking,
        ScoreDialog,
        positions,
    )
    from pid_tune.storage.profiles import Flight, Hardware

    assert list(positions([3, 3, 1, None])) == ["1", "1", "3", "—"]
    flights = [
        Flight(
            (str(i), 0),
            {
                "board": "FC",
                "firmware": "BF",
                "nominal_hz": 2000,
                "parameters": {"rollPID.D": {"value": 26 + i}},
            },
            "uid",
            Hardware("test"),
            None,
            0,
        )
        for i in range(2)
    ]
    history = SimpleNamespace(
        active=flights[0], flights=flights, live={f.key for f in flights}
    )
    rank = FlightRanking(
        history, [(f.key, ["", f"{i}.bbl", str(26 + i)]) for i, f in enumerate(flights)]
    )
    rank.paired = {
        f.key: Summary(6, (3 + i, 15, 12, 4), margin=10) for i, f in enumerate(flights)
    }
    calibration = CalibrationRanking(SimpleNamespace(book=book, effects=effects))
    for widget in (rank, calibration):
        widget.resize(930, 350)
        widget.show()
        widget.draw()
        for idx in range(5):
            widget.goal.setCurrentIndex(idx)
            app.processEvents()
            assert widget.grid.rowCount()
            assert widget.note.height() >= widget.note.heightForWidth(
                widget.note.width()
            )
            assert not widget.grab().isNull()
        widget.close()
    assert rank.grid.item(0, 0).text() == "1"
    rank.grid.setCurrentCell(1, 0)
    assert rank.compare.isEnabled()
    assert rank.breakdown.isEnabled()
    detail = ScoreDialog(rank, rank.results[1])
    detail.resize(860, 510)
    detail.show()
    app.processEvents()
    assert detail.grid.rowCount() == 5
    assert detail.grid.item(0, 4).text().startswith("-")
    assert detail.grid.item(0, 5).text() == "—"
    for label in (detail.note, detail.scores):
        assert label.height() >= label.heightForWidth(label.width())
    assert not detail.grab().isNull()
    detail.close()

    from contextlib import closing

    from pid_tune.desktop.tracking_peaks import PeakDialog
    from pid_tune.importer import Library

    with closing(Library(work / "mixed")) as library:
        flight = library.import_file(source.parents[1] / "btfl_001.bbl")
    peaks = PeakDialog(None, dict(flight["sessions"][0], file=flight["file"]))
    peaks.resize(820, 430)
    peaks.show()
    app.processEvents()
    assert peaks.grid.rowCount() == 6
    assert peaks.windowTitle() == i18n.text("Tracking by mode")
    assert peaks.open_peak.text() == i18n.text("Show peak in curves")
    for item in peaks.findChildren(QLabel):
        assert item.height() >= item.heightForWidth(item.width()), item.text()
    peaks.close()

    from pid_tune.desktop.sweeps import SweepDialog

    sessions = []
    with closing(Library(work / "mixed")) as library:
        for stem in ("pd_06", "pd_08"):
            flight = library.import_file(source.parents[1] / (stem + ".bbl"))
            sessions.append(
                dict(
                    flight["sessions"][0], file=flight["file"], sha256=flight["sha256"]
                )
            )
    sweeps = SweepDialog(None, work / "mixed", sessions)
    sweeps.resize(880, 480)
    loop = QEventLoop()
    sweeps.worker.finished.connect(loop.quit)
    QTimer.singleShot(10000, loop.quit)
    sweeps.show()
    loop.exec()
    app.processEvents()
    assert sweeps.worker is None
    assert sweeps.windowTitle() == i18n.text("Tuning sweeps")
    assert sweeps.scores.rowCount() == 2 and sweeps.classes.rowCount() > 0
    assert sweeps.settings.rowCount() == 3
    sweeps.tabs.setCurrentIndex(1)
    app.processEvents()
    assert sweeps.effort.rowCount() == 15
    assert sweeps.effort.columnCount() == 2
    assert sweeps.effort.viewport().width() > 100
    assert sweeps.effort.item(4, 0).text() == i18n.decimal("13.2")
    for item in sweeps.findChildren(QLabel):
        assert item.height() >= item.heightForWidth(item.width()), item.text()
    sweeps.close()
