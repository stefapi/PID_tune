"""French UI regressions against the native wording in f507d4e."""

import os
import subprocess
import sys
from pathlib import Path

import pytest


def test_native_french_desktop(tmp_path):
    pytest.importorskip("PySide6.QtWidgets")
    # Panel modules initialize translated constants at import time. Use a fresh
    # interpreter so this test is independent of the suite's English UI.
    subprocess.run(
        [sys.executable, __file__, str(tmp_path)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        check=True,
        timeout=60,
    )


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    from pid_tune.desktop.language import configure

    app = QApplication([])
    cache = Path(sys.argv[1])
    configure(app, cache, "fr")

    from pid_tune.desktop.advanced import NOTES
    from pid_tune.desktop.dashboard import ROWS
    from pid_tune.desktop.gains import GainsPanel
    from pid_tune.desktop.window import Window

    window = Window(cache)
    assert [b.accessibleName() for b in window.sidebar.links.values()] == [
        "Vue générale",
        "Diagnostic",
        "Réglages",
        "Avant / Après",
    ]
    window.set_guided(False)
    assert [window.tabs.tabText(i) for i in range(window.tabs.count())] == [
        "Tableau de bord",
        "Courbes",
        "Suivi PID",
        "Filtres et bruit",
        "Événements",
        "Diagnostics",
        "Segments",
        "Réglages",
        "Signaux",
        "Avant / Après",
    ]
    assert ROWS[3] == "Diagnostics"
    gains = GainsPanel(None)
    assert gains.grid.horizontalHeaderItem(6).text() == "1er essai"
    assert NOTES["low_tpa"] == (
        "Si le mode permanent est coupé, le Low TPA peut déjà être inactif "
        "après le premier franchissement. Simulation conditionnelle sur la branche basse active."
    )
    window.close()
