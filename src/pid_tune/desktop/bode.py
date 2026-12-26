"""Logarithmic frequency response shared by Acro tracking and forced sweeps."""

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from .series import Curves, Series

STATUS = {
    "plateau": "Plateau basse fréquence indéterminé",
    "not_seen": "Franchissement −3 dB non observé",
    "gap": "Bande interrompue avant le franchissement −3 dB",
}


class LogPlot(Curves):
    def background_guides(self, p, left, width, start, end):
        if end > start:
            for f in getattr(self, "common", ()):
                x = int(left + width * (f - start) / (end - start))
                p.fillRect(x - 2, 0, 5, self.height() - 26, QColor("#414263"))

    def tick_label(self, value):
        return f"{10**value:.3g} Hz"


class BodeView(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.plot = LogPlot()
        layout.addWidget(self.plot, 1)
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)

    def display(self, curve, empty="Aucune fréquence positive qualifiée"):
        if not curve or not curve.bands:
            self.plot.display([], (), "", empty)
            self.summary.clear()
            self.summary.setToolTip("")
            return
        f = curve.frequency
        end = curve.bands[-1][1]
        sl = slice(1, max(end, 3))
        coherence = np.where(np.isfinite(curve.transfer), curve.coherence, np.nan)
        rows = tuple(
            row[sl]
            for row in (curve.gain_db, curve.phase_deg, coherence, curve.delay_ms)
        )
        self.plot.display(
            [Series(np.log10(f[sl]), rows)],
            ("Gain dB", "Phase °", "Cohérence", "Retard ms"),
            "Hz",
            "",
        )
        bands = [
            f"{f[a]:.2f}–{f[b - 1]:.2f}" if b - a > 1 else f"{f[a]:.2f}"
            for a, b in curve.bands
        ]
        cutoff = (
            STATUS[curve.status]
            if curve.status
            else f"Premier passage −3 dB à {curve.cutoff_hz:.2f} Hz"
        )
        plateau = (
            f"Plateau {curve.plateau_db:+.2f} dB · "
            if curve.plateau_db is not None
            else ""
        )
        self.summary.setToolTip(" · ".join(bands) + " Hz")
        self.summary.setText(
            f"{plateau}{cutoff} · retard apparent sur cinq raies\nCouverture en Hz · "
            + " / ".join(bands[:4])
            + (" …" if len(bands) > 4 else "")
        )
