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
