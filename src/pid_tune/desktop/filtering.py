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

from pid_tune import i18n

from ..analysis.filtering import MIN_WINDOWS, RADIUS, FilterResponse, markers
from ..analysis.noise import Noise
from .response import label
from .series import COLORS, Curves, Series
from .spectral_colors import db

REFUSALS = {
    "few_windows": (
        i18n.text("At least {0} necessary common windows.").format(f"{MIN_WINDOWS}")
    ),
    "edge": i18n.text("Continue and Nyquist excluded from the transfer."),
    "weak": i18n.text("Insufficient power before or after filtering."),
    "incoherent": i18n.text("Coherence less than 0.80."),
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
        self.setWindowTitle(i18n.text("Gyro before and after filtering"))
        self.resize(960, 690)
        layout = QVBoxLayout(self)
        heading = label()
        name = (
            i18n.text("Roll"),
            i18n.text("Pitch"),
            i18n.text("Yaw"),
        )[axis]
        heading.setText(
            i18n.text(
                "{0} · {1}–{2} s · {3} / {4} common windows · Δf {5} Hz · Nyquist {6} Hz\n{7} / {8} Transfer lines · {9} delays · complete chain between gyroUnfilt and gyroADC"
            ).format(
                f"{name}",
                f"{bounds[0] / 1000000.0:.4f}",
                f"{bounds[1] / 1000000.0:.4f}",
                f"{len(r.rows)}",
                f"{len(n.starts)}",
                f"{n.resolution:.3f}",
                f"{n.rate / 2:.2f}",
                f"{np.isfinite(r.transfer).sum()}",
                f"{len(r.frequency)}",
                f"{np.isfinite(r.delay_ms).sum()}",
            )
        )
        layout.addWidget(heading)
        top = QHBoxLayout()
        self.zoom = QComboBox()
        self.zoom.addItem(i18n.text("Up to Nyquist"), n.rate / 2)
        for hz in (150, 300, 600):
            if hz < n.rate / 2:
                self.zoom.addItem(f"0–{hz} Hz", hz)
        top.addWidget(self.zoom)
        self.overlay = QCheckBox(i18n.text("Benchmarks configured"))
        self.overlay.setChecked(bool(self.guides))
        self.overlay.setEnabled(bool(self.guides))
        top.addWidget(self.overlay)
        top.addStretch()
        self.bin = QSpinBox()
        self.bin.setPrefix(i18n.text("Frequency bin "))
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
            or i18n.text("No active and qualified marker in the header.")
        )
        layout.addWidget(config)
        self.tabs = QTabWidget()
        self.density = FrequencyPlot()
        self.response = FrequencyPlot()
        self.energy = FrequencyPlot()
        self.plots = (self.density, self.response, self.energy)
        for plot, title in zip(
            self.plots,
            (
                i18n.text("Common spectra"),
                i18n.text("Attenuation and delay"),
                i18n.text("Power ratio"),
            ),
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
        self.source.setPrefix(i18n.text("Window "))
        bottom.addWidget(self.source)
        self.frames = QLabel()
        bottom.addWidget(self.frames, 1)
        self.open_button = QPushButton(i18n.text("Open in Curves"))
        self.open_button.clicked.connect(self.jump)
        bottom.addWidget(self.open_button)
        close = QPushButton(i18n.text("Close"))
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
            (
                i18n.text("Atten. dB"),
                i18n.text("Coherence"),
                i18n.text("Delay ms"),
            ),
            "Hz",
            "",
        )
        self.energy.display(
            [Series(x, (r.power_ratio_db[:stop],))],
            (i18n.text("Difference dB"),),
            "Hz",
            "",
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
            i18n.text(
                '<span style="color:#5de0cb">Before</span> · <span style="color:#ffba62">After</span> · dB ref. 1 (°/s)²/Hz · averages on the same frames'
            ),
            i18n.text(
                "Positive reduction reduction · coherence ≥ 0.80 · apparent group delay throughout the chain"
            ),
            i18n.text(
                "10 log₁₀ (PSD before / PSD after) · Energy comparison, even in low coherence"
            ),
        ][self.tabs.currentIndex()]
        if self.overlay.isChecked():
            legend += i18n.text(" · dotted orange and purple areas from log")
        self.legend.setText(legend)
        reason = REFUSALS.get(r.reasons[i], "")
        if not reason:
            reason = (
                (
                    i18n.text("Regression on {0}–{1} Hz").format(
                        f"{r.frequency[i - RADIUS]:.2f}",
                        f"{r.frequency[i + RADIUS]:.2f}",
                    )
                )
                if np.isfinite(r.delay_ms[i])
                else i18n.text(
                    "Masked delay · five consecutive consistent lines required around the frequency."
                )
            )
        self.readout.setText(
            i18n.text(
                "PSD before/after · {0} / {1} (°/s)²/Hz · ratio {2}\nAttenuation {3} · coherence {4} · delay {5}\n{6}"
            ).format(
                f"{number(r.before[i])}",
                f"{number(r.after[i])}",
                f"{number(r.power_ratio_db[i], ' dB')}",
                f"{number(r.attenuation_db[i], ' dB')}",
                f"{number(r.coherence[i])}",
                f"{number(r.delay_ms[i], ' ms')}",
                f"{reason}",
            )
        )
        row = r.rows[self.source.value() - 1]
        first = self.n.starts[row]
        self.frames.setText(
            i18n.text("{0} s · Frames {1}–{2}").format(
                f"{self.n.centers_us[row] / 1000000.0:.5f}",
                f"{first}",
                f"{first + self.n.size - 1}",
            )
        )

    def jump(self):
        self.target = int(self.r.rows[self.source.value() - 1]), self.bin.value()
        self.accept()
