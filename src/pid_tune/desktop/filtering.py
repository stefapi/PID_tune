"""Linked inspection of synchronized gyro spectra and apparent chain response."""

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
)

from ..analysis.filtering import MIN_WINDOWS, RADIUS, FilterResponse, markers
from ..analysis.noise import Noise
from .response import label
from .series import COLORS, Curves, Series
from .spectral_colors import db

REFUSALS = {
    "few_windows": f"Au moins {MIN_WINDOWS} fenêtres communes nécessaires.",
    "edge": "Continu et Nyquist exclus du transfert.",
    "weak": "Puissance insuffisante avant ou après filtrage.",
    "incoherent": "Cohérence inférieure à 0,80.",
}


class FrequencyPlot(Curves):
    picked = Signal(int)

    def __init__(self):
        super().__init__()
        self.markers = ()
        self.index = 0

    def background_guides(self, p, left, width, start, end):
        def x(hz):
            return left + round(width * (hz - start) / (end - start))

        for marker in self.markers:
            if marker.low > end:
                continue
            if marker.low == marker.high:
                p.setPen(QPen(QColor("#ffba62"), 1, Qt.PenStyle.DashLine))
                p.drawLine(x(marker.low), 0, x(marker.low), self.height() - 28)
            else:
                p.fillRect(
                    x(marker.low),
                    0,
                    x(min(marker.high, end)) - x(marker.low),
                    self.height() - 28,
                    QColor(156, 132, 255, 42),
                )
        pos = x(self.lines[0].x[self.index])
        p.setPen(QPen(QColor("#e6f4ff"), 1, Qt.PenStyle.DotLine))
        p.drawLine(pos, 0, pos, self.height() - 28)

    def mousePressEvent(self, event):
        left, width = self.x_geometry()
        fraction = (event.position().x() - left) / width
        if self.lines and 0 <= fraction <= 1:
            self.picked.emit(round(fraction * (len(self.lines[0].x) - 1)))


def number(value, unit=""):
    return f"{value:.4g}{unit}" if np.isfinite(value) else "—"


class FilterDialog(QDialog):
    def __init__(
        self, parent, n: Noise, r: FilterResponse, session: dict, axis: int, bounds
    ):
        super().__init__(parent)
        self.n = n
        self.r = r
        self.guides = markers(session)
        self.target: tuple[int, int] | None = None
        self.setWindowTitle("Gyro avant et après filtrage")
        self.resize(960, 690)
        layout = QVBoxLayout(self)
        heading = label()
        name = ("Roulis", "Tangage", "Lacet")[axis]
        heading.setText(
            f"{name} · {bounds[0] / 1e6:.4f}–{bounds[1] / 1e6:.4f} s · {len(r.rows)} / {len(n.starts)} fenêtres communes · Δf {n.resolution:.3f} Hz · Nyquist {n.rate / 2:.2f} Hz\n"
            f"{np.isfinite(r.transfer).sum()} / {len(r.frequency)} raies de transfert · {np.isfinite(r.delay_ms).sum()} retards · chaîne complète entre gyroUnfilt et gyroADC"
        )
        layout.addWidget(heading)
        top = QHBoxLayout()
        self.zoom = QComboBox()
        self.zoom.addItem("Jusqu’à Nyquist", n.rate / 2)
        for hz in (150, 300, 600):
            if hz < n.rate / 2:
                self.zoom.addItem(f"0–{hz} Hz", hz)
        top.addWidget(self.zoom)
        self.overlay = QCheckBox("Repères configurés")
        self.overlay.setChecked(bool(self.guides))
        self.overlay.setEnabled(bool(self.guides))
        top.addWidget(self.overlay)
        top.addStretch()
        self.bin = QSpinBox()
        self.bin.setPrefix("Raie ")
        top.addWidget(self.bin)
        self.freq = QLabel()
        self.freq.setMinimumWidth(100)
        top.addWidget(self.freq)
        layout.addLayout(top)
        config = label()
        config.setText(
            "   ·   ".join(
                f"{m.name} {m.low:g}"
                + (f"–{m.high:g}" if m.high != m.low else "")
                + " Hz"
                for m in self.guides
            )
            or "Aucun repère actif et qualifié dans l’en-tête."
        )
        layout.addWidget(config)
        self.tabs = QTabWidget()
        self.density = FrequencyPlot()
        self.response = FrequencyPlot()
        self.energy = FrequencyPlot()
        self.plots = (self.density, self.response, self.energy)
        for plot, title in zip(
            self.plots,
            ("Spectres communs", "Atténuation et retard", "Rapport de puissance"),
            strict=True,
        ):
            self.tabs.addTab(plot, title)
            plot.picked.connect(self.bin.setValue)
        layout.addWidget(self.tabs, 1)
        self.legend = QLabel()
        self.legend.setWordWrap(True)
        layout.addWidget(self.legend)
        self.readout = label()
        layout.addWidget(self.readout)
        bottom = QHBoxLayout()
        self.source = QSpinBox()
        self.source.setRange(1, len(r.rows))
        self.source.setPrefix("Fenêtre ")
        bottom.addWidget(self.source)
        self.frames = QLabel()
        bottom.addWidget(self.frames, 1)
        self.open_button = QPushButton("Ouvrir dans Courbes")
        self.open_button.clicked.connect(self.jump)
        bottom.addWidget(self.open_button)
        close = QPushButton("Fermer")
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        layout.addLayout(bottom)
        self.source.valueChanged.connect(self.describe)
        self.bin.valueChanged.connect(self.describe)
        self.tabs.currentChanged.connect(self.describe)
        self.zoom.currentIndexChanged.connect(self.redraw)
        self.overlay.toggled.connect(self.redraw)
        self.redraw()
        self.bin.setValue(min(round(40 / n.resolution), self.bin.maximum()))

    def redraw(self):
        r = self.r
        stop = max(
            2, int(r.frequency.searchsorted(self.zoom.currentData(), side="right"))
        )
        self.bin.setMaximum(stop - 1)
        x = r.frequency[:stop]
        for plot in self.plots:
            plot.markers = self.guides if self.overlay.isChecked() else ()
        self.density.display(
            [
                Series(x, (db(r.before[:stop]),), COLORS[0]),
                Series(x, (db(r.after[:stop]),), COLORS[1]),
            ],
            ("PSD dB",),
            "Hz",
            "",
        )
        self.response.display(
            [
                Series(
                    x, (r.attenuation_db[:stop], r.coherence[:stop], r.delay_ms[:stop])
                )
            ],
            ("Attén. dB", "Cohérence", "Retard ms"),
            "Hz",
            "",
        )
        self.energy.display(
            [Series(x, (r.power_ratio_db[:stop],))], ("Écart dB",), "Hz", ""
        )
        self.describe()

    def describe(self):
        i = self.bin.value()
        r = self.r
        for plot in self.plots:
            plot.index = i
            plot.update()
        self.freq.setText(f"{r.frequency[i]:.3f} Hz")
        legend = [
            '<span style="color:#5de0cb">Avant</span> · <span style="color:#ffba62">Après</span> · dB réf. 1 (°/s)²/Hz · moyennes sur les mêmes trames',
            "Atténuation positive en réduction · cohérence ≥ 0,80 · retard de groupe apparent de toute la chaîne",
            "10 log₁₀ (PSD avant / PSD après) · comparaison énergétique, même en faible cohérence",
        ][self.tabs.currentIndex()]
        if self.overlay.isChecked():
            legend += " · pointillés orange et zones violettes issus du log"
        self.legend.setText(legend)
        reason = REFUSALS.get(r.reasons[i], "")
        if not reason:
            reason = (
                f"Régression sur {r.frequency[i - RADIUS]:.2f}–{r.frequency[i + RADIUS]:.2f} Hz"
                if np.isfinite(r.delay_ms[i])
                else "Retard masqué · cinq raies cohérentes consécutives requises autour de la fréquence."
            )
        self.readout.setText(
            f"PSD avant / après · {number(r.before[i])} / {number(r.after[i])} (°/s)²/Hz · rapport {number(r.power_ratio_db[i], ' dB')}\n"
            f"Atténuation {number(r.attenuation_db[i], ' dB')} · cohérence {number(r.coherence[i])} · retard {number(r.delay_ms[i], ' ms')}\n{reason}"
        )
        row = r.rows[self.source.value() - 1]
        first = self.n.starts[row]
        self.frames.setText(
            f"{self.n.centers_us[row] / 1e6:.5f} s · trames {first}–{first + self.n.size - 1}"
        )

    def jump(self):
        self.target = int(self.r.rows[self.source.value() - 1]), self.bin.value()
        self.accept()
