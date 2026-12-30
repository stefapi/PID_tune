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

from pid_tune import i18n

from ..analysis.noise import Noise
from ..analysis.regimes import Conditions, Map, persistent_peaks, regime_map
from .response import label
from .spectral_colors import FLOOR, db, spectral_palette

UNITS = {"gas": "%", "rpm": i18n.text("rpm"), "electrical": "eRPM"}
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
                    self.rect(),
                    Qt.AlignmentFlag.AlignCenter,
                    i18n.text("Heatmap unavailable"),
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
        origin=None,
    ):
        if origin is None:
            origin = i18n.text("log")
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Throttle, motor speeds and persistent peaks"))
        self.resize(990, 720)
        self.n = n
        self.source = source
        self.target: tuple[int, int, tuple[str, ...]] | None = None
        self.unit = f"({unit})²/Hz"
        layout = QVBoxLayout(self)
        heading = label()
        heading.setText(
            i18n.text(
                "{0} · {1} windows Δf {2} Hz · Nyquist {3} Hz · dB ref. 1 {4}"
            ).format(
                f"{name}",
                f"{len(n.starts)}",
                f"{n.resolution:.3f}",
                f"{n.rate / 2:.2f}",
                f"{self.unit}",
            )
        )
        layout.addWidget(heading)
        top = QHBoxLayout()
        self.mode = QComboBox()
        for title, mode in [
            (i18n.text("Mixer throttle"), "gas"),
            (i18n.text("Mechanical speed"), "rpm"),
            (i18n.text("Electrical telemetry"), "electrical"),
        ]:
            self.mode.addItem(title, mode)
        top.addWidget(self.mode)
        self.motor = QComboBox()
        for key in source.electrical:
            self.motor.addItem(
                (
                    i18n.text("Motor {0} · {1}").format(
                        f"{int(key[5:-1]) + 1}", f"{key}"
                    )
                ),
                key,
            )
        top.addWidget(self.motor, 1)
        top.addWidget(
            QLabel(
                (i18n.text("Poles · {0}").format(f"{origin}"))
                if source.poles
                else i18n.text("Temporary poles")
            )
        )
        self.poles = QSpinBox()
        self.poles.setRange(0, 254)
        self.poles.setSingleStep(2)
        self.poles.setKeyboardTracking(False)
        self.poles.setSpecialValueText(i18n.text("Unknown", context="regimes"))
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
                i18n.text("Candidate peak"),
                i18n.text("Frequency (Hz)"),
                i18n.text("Classes"),
                i18n.text("Speed/throttle"),
                i18n.text("Width (Hz)"),
                f"Ampl. ({unit})",
                "PSD (dB)",
                i18n.text("Prominence (dB)"),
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
        self.window_box.setPrefix(i18n.text("Source "))
        bottom.addWidget(self.window_box)
        self.frames = QLabel()
        bottom.addWidget(self.frames, 1)
        self.open_button = QPushButton(i18n.text("Open in Curves"))
        self.open_button.clicked.connect(self.jump)
        bottom.addWidget(self.open_button)
        close = QPushButton(i18n.text("Close"))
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
            note = i18n.text("There is no valid ERPM window for this motor.")
        elif valid:
            note = "eRPM = champ × 100 · "
            note += (
                (i18n.text("RPM = eRPM ÷ {0} pole pairs.").format(f"{poles // 2}"))
                if poles
                else i18n.text(
                    "Indicate an even number of poles for rpm and harmonics."
                )
            )
        if self.source.throttle is None:
            note += i18n.text(" Mixer throttle unavailable.")
        self.info.setText(note)
        self.info.setToolTip(
            i18n.text(
                "Whole windows required. Throttle between 0 and 100%, eRPM strictly positive and at most 1,200,000. Adjacent windows overlap by 50%."
            )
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
            i18n.text("{0} / {1} windows retained · grey without data. {2}").format(
                f"{sum(map(len, g.members))}", f"{len(self.n.starts)}", f"{note}"
            )
        )
        harmonics = "&nbsp;&nbsp;&nbsp;".join(
            f'<span style="color:{color}">H{i} · ×{i}</span>'
            for i, color in enumerate(COLORS, 1)
            if np.isfinite(g.harmonic(i, self.n.rate / 2)).any()
        )
        self.legend.setText(
            harmonics + i18n.text("   · Rotation measured by class")
            if harmonics
            else i18n.text("No mechanical overlay on this heatmap")
        )
        self.peaks = persistent_peaks(g, self.n.frequency)
        self.table.setRowCount(len(self.peaks))
        for i, p in enumerate(self.peaks):
            freq = self.n.frequency[p.bins]
            values = [
                (i18n.text("Near H{0}").format(f"{p.rank}"))
                if p.rank
                else i18n.text("Fixed"),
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
            i18n.text(
                "RMS peak amplitude per bin. Half-power width, amplitude, density and prominence are medians across bins with detections. The RPM range may include gaps."
            )
        )
        self.status.setText(
            i18n.text(
                "{0} · ≥ 6 dB above the noise floor in at least 4 bins and 50% of eligible bins. No mechanical cause established."
            ).format(f"{len(self.peaks)}")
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
            self.cell.setText(title + i18n.text(" · no window"))
            return
        self.cell.setText(
            (
                i18n.text("{0} · Mean PSD {1} {2} · {3} windows").format(
                    f"{title}", f"{g.psd[i, k]:.5g}", f"{self.unit}", f"{total}"
                )
            )
            + (
                (
                    i18n.text(" · rotation {0} Hz on {1} windows").format(
                        f"{g.rotation[i]:.2f}", f"{g.coverage[i]}"
                    )
                )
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
                i18n.text("{0} s · Frames {1}–{2}").format(
                    f"{self.n.centers_us[index] / 1000000.0:.4f}",
                    f"{first}",
                    f"{first + self.n.size - 1}",
                )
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
