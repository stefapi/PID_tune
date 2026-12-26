"""Condition maps with native window drill-down."""

import numpy as np
from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..analysis.noise import Noise
from ..analysis.regimes import Conditions, Map, persistent_peaks, regime_map
from .response import label
from .spectral_colors import FLOOR, db, spectral_palette

UNITS = {"gas": "%", "rpm": "tr/min", "electrical": "eRPM"}
COLORS = ("#ffffff", "#ffcb54", "#ff8ac0")


class RegimeChart(QWidget):
    clicked = Signal(int, int)

    def __init__(self, n: Noise) -> None:
        super().__init__()
        self.setMinimumHeight(210)
        self.n = n
        self.grid: Map | None = None
        self.palette_colors = spectral_palette()
        self.marker = None
        self.high = max(-110, float(np.ceil(db(np.percentile(n.psd, 99.9)) / 10) * 10))
        self.low = max(FLOOR, self.high - 90)
        self.highlight = None

    def display(self, grid):
        self.grid = grid
        self.marker = self.highlight = None
        if grid:
            scaled = (db(grid.psd) - self.low) / (self.high - self.low)
            pixels = np.ascontiguousarray(
                np.where(np.isnan(scaled), 0, 1 + 254 * np.clip(scaled, 0, 1))[
                    :, ::-1
                ].T,
                dtype=np.uint8,
            )
            h, w = pixels.shape
            img = QImage(pixels.data, w, h, w, QImage.Format.Format_Indexed8)
            img.setColorTable(self.palette_colors)
            self.image = img.copy()
        self.update()

    def area(self):
        return QRect(69, 12, max(1, self.width() - 171), max(2, self.height() - 44))

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.fillRect(self.rect(), QColor("#121d30"))
            g = self.grid
            if g is None:
                p.setPen(QColor("#c1cee1"))
                p.drawText(
                    self.rect(), Qt.AlignmentFlag.AlignCenter, "Carte indisponible"
                )
                return
            rect = self.area()
            w, h = rect.width(), rect.height()
            p.drawImage(rect, self.image)
            for i in range(h):
                p.setPen(
                    QColor.fromRgb(self.palette_colors[255 - int(i * 254 / (h - 1))])
                )
                p.drawLine(
                    rect.right() + 9, rect.top() + i, rect.right() + 18, rect.top() + i
                )
            p.setPen(QColor("#c1cee1"))
            for k in range(5):
                f = k / 4
                y = int(rect.bottom() - f * (h - 12))
                p.drawText(5, y, f"{f * self.n.rate / 2:.0f} Hz")
                p.drawText(
                    rect.right() + 23,
                    y,
                    f"{self.low + f * (self.high - self.low):.1f} dB",
                )
                p.drawText(
                    int(rect.left() + w * f) - 30,
                    rect.bottom() + 23,
                    f"{f * g.edges[-1]:g} {UNITS[g.mode]}",
                )

            def point(group, bin_index):
                return int(rect.left() + (group + 0.5) * w / len(g.members)), int(
                    rect.top() + h - (bin_index + 0.5) * h / len(self.n.frequency)
                )

            p.setClipRect(rect)
            for rank, color in enumerate(COLORS, 1):
                last = None
                p.setPen(QPen(QColor(color), 1.5, Qt.PenStyle.DashLine))
                for i, hz in enumerate(g.harmonic(rank, self.n.rate / 2)):
                    if not np.isfinite(hz):
                        last = None
                        continue
                    here = point(i, hz / self.n.resolution)
                    if last is not None:
                        p.drawLine(*last, *here)
                    p.drawPoint(*here)
                    last = here
            if self.highlight:
                p.setPen(QPen(QColor("#ffffff"), 2))
                for i, k in zip(
                    self.highlight.groups, self.highlight.bins, strict=True
                ):
                    x, y = point(i, k)
                    p.drawEllipse(x - 3, y - 3, 6, 6)
            if self.marker:
                x, y = point(*self.marker)
                p.setPen(QPen(QColor("#ffffff"), 1))
                p.drawLine(x, rect.top(), x, rect.bottom())
                p.drawLine(rect.left(), y, rect.right(), y)

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        rect = self.area()
        if self.grid and rect.contains(pos):
            i = int(
                (pos.x() - rect.left() + 0.5) * len(self.grid.members) / rect.width()
            )
            j = int(
                (rect.bottom() - pos.y() + 0.5) * len(self.n.frequency) / rect.height()
            )
            self.clicked.emit(i, j)


class RegimeDialog(QDialog):
    def __init__(
        self,
        parent,
        n: Noise,
        source: Conditions,
        name,
        unit,
        local,
        *,
        origin="journal",
    ):
        super().__init__(parent)
        self.setWindowTitle("Gaz, régimes moteur et pics persistants")
        self.resize(990, 720)
        self.n = n
        self.source = source
        self.target: tuple[int, int, tuple[str, ...]] | None = None
        self.unit = f"({unit})²/Hz"
        layout = QVBoxLayout(self)
        heading = label()
        heading.setText(
            f"{name} · {len(n.starts)} fenêtres · Δf {n.resolution:.3f} Hz · Nyquist {n.rate / 2:.2f} Hz · dB réf. 1 {self.unit}"
        )
        layout.addWidget(heading)
        top = QHBoxLayout()
        self.mode = QComboBox()
        for title, mode in [
            ("Gaz du mélangeur", "gas"),
            ("Régime mécanique", "rpm"),
            ("Télémétrie électrique", "electrical"),
        ]:
            self.mode.addItem(title, mode)
        top.addWidget(self.mode)
        self.motor = QComboBox()
        for key in source.electrical:
            self.motor.addItem(f"Moteur {int(key[5:-1]) + 1} · {key}", key)
        top.addWidget(self.motor, 1)
        top.addWidget(
            QLabel(f"Pôles · {origin}" if source.poles else "Pôles temporaires")
        )
        self.poles = QSpinBox()
        self.poles.setRange(0, 254)
        self.poles.setSingleStep(2)
        self.poles.setKeyboardTracking(False)
        self.poles.setSpecialValueText("Inconnus")
        self.poles.setValue(source.poles or local or 0)
        self.poles.setEnabled(source.poles is None and bool(source.electrical))
        top.addWidget(self.poles)
        layout.addLayout(top)
        self.info = label()
        layout.addWidget(self.info)
        self.chart = RegimeChart(n)
        self.chart.clicked.connect(self.select)
        layout.addWidget(self.chart, 1)
        self.legend = QLabel()
        layout.addWidget(self.legend)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            [
                "Pic candidat",
                "Fréquence (Hz)",
                "Classes",
                "Régime / gaz",
                "Largeur (Hz)",
                f"Ampl. ({unit})",
                "PSD (dB)",
                "Relief (dB)",
            ]
        )
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setFixedHeight(138)
        self.table.cellClicked.connect(self.pick_peak)
        self.table.cellActivated.connect(self.pick_peak)
        layout.addWidget(self.table)
        self.status = label()
        layout.addWidget(self.status)
        self.cell = label()
        layout.addWidget(self.cell)
        bottom = QHBoxLayout()
        self.window_box = QSpinBox()
        self.window_box.setPrefix("Source ")
        bottom.addWidget(self.window_box)
        self.frames = QLabel()
        bottom.addWidget(self.frames, 1)
        self.open_button = QPushButton("Ouvrir dans Courbes")
        self.open_button.clicked.connect(self.jump)
        bottom.addWidget(self.open_button)
        close = QPushButton("Fermer")
        close.clicked.connect(self.reject)
        bottom.addWidget(close)
        layout.addLayout(bottom)
        self.window_box.valueChanged.connect(self.describe)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.motor.currentIndexChanged.connect(self.refresh)
        self.poles.valueChanged.connect(self.refresh)
        self.refresh()

    def local_poles(self):
        value = self.poles.value()
        return value if self.source.poles is None and value and not value % 2 else None

    def refresh(self):
        motor = self.motor.currentData()
        poles = self.source.poles or self.local_poles()
        valid = motor and np.isfinite(self.source.electrical[motor]).any()
        modes = [
            self.source.throttle is not None
            and np.isfinite(self.source.throttle).any(),
            valid and poles,
            valid,
        ]
        for i, enabled in enumerate(modes):
            self.mode.model().item(i).setEnabled(bool(enabled))
        if not modes[self.mode.currentIndex()] and any(modes):
            self.mode.setCurrentIndex(next(i for i, v in enumerate(modes) if v))
            return
        self.grid = None
        self.rows = []
        self.table.setRowCount(0)
        self.cell.clear()
        self.frames.clear()
        self.status.clear()
        self.legend.clear()
        self.window_box.setEnabled(False)
        self.window_box.setRange(0, 0)
        self.window_box.setSuffix("")
        self.open_button.setEnabled(False)
        note = self.source.reason
        if motor and not valid:
            note = "Aucune fenêtre eRPM valide pour ce moteur."
        elif valid:
            note = "eRPM = champ × 100 · "
            note += (
                f"tr/min = eRPM ÷ {poles // 2} paires de pôles."
                if poles
                else "Indiquer un nombre pair de pôles pour les tr/min et harmoniques."
            )
        if self.source.throttle is None:
            note += " Gaz du mélangeur absents."
        self.info.setText(note)
        self.info.setToolTip(
            "Fenêtres entières requises. Gaz entre 0 et 100 %, eRPM strictement positifs et au plus 1 200 000. Les fenêtres successives se recouvrent de moitié."
        )
        try:
            g = regime_map(self.n, self.source, self.mode.currentData(), motor, poles)
        except ValueError as exc:
            self.chart.display(None)
            self.status.setText(str(exc))
            return
        self.grid = g
        self.chart.display(g)
        self.info.setText(
            f"{sum(map(len, g.members))} / {len(self.n.starts)} fenêtres retenues · gris sans données. {note}"
        )
        harmonics = "&nbsp;&nbsp;&nbsp;".join(
            f'<span style="color:{color}">H{i} · ×{i}</span>'
            for i, color in enumerate(COLORS, 1)
            if np.isfinite(g.harmonic(i, self.n.rate / 2)).any()
        )
        self.legend.setText(
            harmonics + "   ·   Rotation mesurée par classe"
            if harmonics
            else "Pas de superposition mécanique sur cette carte"
        )
        self.peaks = persistent_peaks(g, self.n.frequency)
        self.table.setRowCount(len(self.peaks))
        for i, p in enumerate(self.peaks):
            freq = self.n.frequency[p.bins]
            values = [
                f"Proche H{p.rank}" if p.rank else "Fixe",
                f"{freq.min():.1f}–{freq.max():.1f}",
                f"{len(freq)} / {p.eligible}",
                f"{g.edges[p.groups[0]]:g}–{g.edges[p.groups[-1] + 1]:g} {UNITS[g.mode]}",
                f"{p.width_hz:.1f}",
                f"{p.amplitude:.3g}",
                f"{db(p.density):.1f}",
                f"{p.prominence_db:.1f}",
            ]
            for j, text in enumerate(values):
                self.table.setItem(i, j, QTableWidgetItem(text))
        self.table.resizeColumnsToContents()
        self.table.setToolTip(
            "Amplitude crête quadratique par classe. Largeur à mi-puissance, amplitude, densité et relief médians sur les classes détectées. Les bornes de régime peuvent inclure des classes sans détection."
        )
        self.status.setText(
            f"{len(self.peaks)} candidats · ≥ 6 dB au-dessus du fond sur au moins 4 classes et 50 % des classes admissibles. Aucune cause mécanique établie."
        )
        if self.peaks:
            self.pick_peak(0, 0)
        else:
            self.select(*np.unravel_index(np.nanargmax(g.psd), g.psd.shape))

    def pick_peak(self, row, col):
        peak = self.peaks[row]
        pos = self.grid.psd[peak.groups, peak.bins].argmax()
        self.select(peak.groups[pos], peak.bins[pos])
        self.chart.highlight = peak
        self.table.selectRow(row)

    def select(self, i, k):
        g = self.grid
        self.table.clearSelection()
        self.chart.highlight = None
        self.chart.marker = (i, k)
        self.chart.update()
        self.column = int(k)
        self.rows = g.members[i]
        total = len(self.rows)
        title = f"{g.edges[i]:g}–{g.edges[i + 1]:g} {UNITS[g.mode]} · {self.n.frequency[k]:.2f} Hz"
        self.open_button.setEnabled(bool(total))
        self.window_box.setEnabled(bool(total))
        self.window_box.setRange(int(total > 0), total)
        self.window_box.setSuffix(f" / {total}")
        self.frames.clear()
        if not total:
            self.cell.setText(title + " · aucune fenêtre")
            return
        self.cell.setText(
            f"{title} · PSD moyenne {g.psd[i, k]:.5g} {self.unit} · {total} fenêtres"
            + (
                f" · rotation {g.rotation[i]:.2f} Hz sur {g.coverage[i]} fenêtres"
                if g.coverage[i]
                else ""
            )
        )
        self.window_box.setValue(int(self.n.psd[self.rows, k].argmax()) + 1)
        self.describe()

    def describe(self):
        if len(self.rows) and self.window_box.value():
            index = self.rows[self.window_box.value() - 1]
            first = self.n.starts[index]
            self.frames.setText(
                f"{self.n.centers_us[index] / 1e6:.4f} s · trames {first}–{first + self.n.size - 1}"
            )

    def jump(self):
        if len(self.rows):
            keys = []
            if self.grid.mode == "gas":
                keys.append("setpoint[3]")
            if self.motor.currentData():
                keys.append(self.motor.currentData())
            self.target = (
                int(self.rows[self.window_box.value() - 1]),
                self.column,
                tuple(keys),
            )
            self.accept()
