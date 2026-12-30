"""Overlay frozen analyses from the current flight session."""

from math import isinf

import numpy as np
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
)

from pid_tune import i18n

from ..analysis.response import common_transfer
from ..analysis.tracking import Tracking
from .response import REASONS, ResponseDialog, label, plot_responses
from .series import COLORS, Curves, Series

AXES = (i18n.text("Roll"), i18n.text("Pitch"), i18n.text("Yaw"))


def conditions(result: Tracking) -> str:
    f = result.filters
    direction = {
        "all": i18n.text("All senses"),
        "positive": "positive",
        "negative": i18n.text("negative"),
        "zero": i18n.text("zero"),
    }[f.direction]
    gas = (
        i18n.text("All throttle", context="comparison")
        if not f.throttle
        else (
            i18n.text("throttle {0}–{1} %").format(
                f"{f.throttle[0]:g}", f"{f.throttle[1]:g}"
            )
        )
    )
    high = "∞" if isinf(f.amplitude_max) else f"{f.amplitude_max:g}"
    return i18n.text("{0}–{1} s · {2} · setpoint {3} · amplitude {4}–{5} °/s").format(
        f"{result.start_us / 1000000.0:.6f}",
        f"{result.end_us / 1000000.0:.6f}",
        f"{gas}",
        f"{direction}",
        f"{f.amplitude_min:g}",
        f"{high}",
    )


class ComparisonDialog(QDialog):
    def __init__(self, parent, current: Tracking, baseline: Tracking | None):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Overlay · Free Acro"))
        self.resize(990, 680)
        self.peak_frame: int | None = None
        self.current = current
        self.baseline = baseline
        self.target: tuple[int, int, int] | None = None
        layout = QVBoxLayout(self)
        self.mode = QComboBox()
        self.mode.addItem(i18n.text("Three axes · current analysis"))
        if baseline is not None and baseline is not current:
            self.mode.addItems(
                [
                    (i18n.text("{0} · reference A and analysis B").format(f"{name}"))
                    for name in AXES
                ]
            )
            self.mode.setCurrentIndex(1)
        layout.addWidget(self.mode)
        self.context = label()
        layout.addWidget(self.context)
        self.table = QTableWidget()
        self.table.verticalHeader().hide()
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        self.tabs = QTabWidget()
        self.measured = Curves()
        self.transfer = Curves()
        self.step = Curves()
        self.tabs.addTab(self.measured, i18n.text("Measured peaks · °/s"))
        self.tabs.addTab(self.transfer, i18n.text("Welch transfer function"))
        self.tabs.addTab(self.step, i18n.text("Reconstructed"))
        layout.addWidget(self.tabs, 1)
        self.info = label()
        layout.addWidget(self.info)
        row = QHBoxLayout()
        self.source = QComboBox()
        row.addWidget(QLabel(i18n.text("Source")))
        row.addWidget(self.source, 1)
        self.solo = QCheckBox(i18n.text("Isolate the source"))
        self.solo.toggled.connect(self.redraw)
        row.addWidget(self.solo)
        self.open_peak = QPushButton(i18n.text("Open the peak in Curves"))
        self.open_peak.clicked.connect(self.jump)
        row.addWidget(self.open_peak)
        self.inspect = QPushButton(i18n.text("Detail Welch and Wiener..."))
        self.inspect.clicked.connect(self.details)
        row.addWidget(self.inspect)
        close = QPushButton(i18n.text("Close"))
        close.clicked.connect(self.reject)
        row.addWidget(close)
        layout.addLayout(row)
        self.source.currentIndexChanged.connect(self.update_buttons)
        self.table.cellClicked.connect(
            lambda row, col: self.source.setCurrentIndex(row)
        )
        self.mode.currentIndexChanged.connect(self.refresh)
        self.tabs.currentChanged.connect(self.describe)
        self.refresh()

    def refresh(self):
        index = self.mode.currentIndex() - 1
        if index >= 0 and self.baseline:
            self.entries = [("A", self.baseline, index), ("B", self.current, index)]
            self.context.setText(
                f"A   {conditions(self.baseline)}\nB   {conditions(self.current)}"
            )
        else:
            self.entries = [(name, self.current, i) for i, name in enumerate(AXES)]
            self.context.setText(conditions(self.current))
        self.source.clear()
        headers = [
            i18n.text("Source"),
            i18n.text("Duration (s)"),
            "RMS (°/s)",
            i18n.text("Peak at (s)"),
            i18n.text("Windows"),
            i18n.text("Retained frequencies"),
            i18n.text("Rise (ms)"),
            i18n.text("Dec. (%)"),
            "Stab. (ms)",
        ]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(self.entries))
        for row, (name, analysis, i) in enumerate(self.entries):
            axis = analysis.axes[i]
            self.source.addItem(name)
            m, r, t = axis.metrics, axis.response, axis.trace
            cells = [name] + ["—"] * (len(headers) - 1)
            if m and t:
                cells[1:4] = [
                    f"{m.duration_us / 1e6:.4f}",
                    f"{m.rms:.2f}",
                    f"{m.peak_us / 1e6:.6f}",
                ]
            if r:
                s = r.spectrum
                cells[4:6] = [
                    str(len(s.starts)),
                    f"{s.accepted.sum()} / {len(s.frequency)}",
                ]
                if r.step:
                    cells[6:] = [
                        i18n.text("Not observed") if v is None else f"{v:.2f}"
                        for v in (
                            r.step.rise_ms,
                            r.step.overshoot_pct,
                            r.step.settling_ms,
                        )
                    ]
            for j, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if j == 0:
                    item.setBackground(QColor(COLORS[row]))
                    item.setForeground(QColor("#121d30"))
                self.table.setItem(row, j, item)
        self.table.resizeColumnsToContents()
        self.table.setFixedHeight(
            self.table.horizontalHeader().height()
            + sum(self.table.rowHeight(i) for i in range(len(self.entries)))
            + 23
        )
        self.redraw()

    def redraw(self):
        traces = []
        responses = []
        self.shown_entries = []
        for row, entry in enumerate(self.entries):
            if self.solo.isChecked() and row != self.source.currentIndex():
                responses.append(None)
                continue
            self.shown_entries.append(entry)
            _, analysis, i = entry
            axis = analysis.axes[i]
            responses.append(axis.response)
            t = axis.trace
            if t:
                traces.append(
                    Series(
                        t.time_ms, (t.target, t.gyro, t.target - t.gyro), COLORS[row]
                    )
                )
        self.measured.display(
            traces,
            (
                i18n.text("Setpoint"),
                i18n.text("Gyro"),
                i18n.text("Error"),
            ),
            "ms",
            i18n.text("No peaks measured"),
            bounds=(-100, 100),
        )
        plot_responses(self.transfer, self.step, responses)
        self.describe()

    def describe(self):
        tab = self.tabs.currentIndex()
        notes = []
        if tab == 0:
            notes.append(
                i18n.text(
                    "Each series is centered on its own absolute maximum error. Native tracks at ±100 ms in the retained continuous range. The peaks can correspond to different maneuvers."
                )
            )
        elif tab == 1:
            spectra = [
                a.axes[i].response.spectrum
                for _, a, i in self.shown_entries
                if a.axes[i].response
            ]
            if len(spectra) == len(self.shown_entries) and len(spectra) > 1:
                freq, h = common_transfer(*spectra)
                notes.append(
                    (
                        i18n.text("Only common frequency · {0} Hz.").format(
                            f"{freq[0]:.3f}"
                        )
                    )
                    if len(freq) == 1
                    else (
                        i18n.text(
                            "{0} shared frequencies passed validation without interpolation."
                        ).format(f"{len(freq)}")
                    )
                )
                if len(freq) > 1 and len(h) == 2:
                    distance = np.sqrt(np.mean(abs(h[1] - h[0]) ** 2))
                    notes.append(
                        i18n.text(
                            "Complex RMS difference |Hᵦ − Hₐ| across these frequencies · {0}."
                        ).format(f"{distance:.4g}")
                    )
            notes.append(
                i18n.text(
                    "Rejected frequencies appear as gaps. Throttle values come from the mixer."
                )
            )
        else:
            notes.append(
                i18n.text(
                    "Wiener · experimental unitary step. Coloured areas cover the extrema of four temporal blocks."
                )
            )
        for name, a, i in self.shown_entries:
            axis = a.axes[i]
            r = axis.response
            if not axis.metrics:
                notes.append(
                    i18n.text("{0} · no exploitable tracking").format(f"{name}")
                )
            elif tab and not r:
                notes.append(i18n.text("{0} · rate unavailable").format(f"{name}"))
            elif tab == 1 and r:
                spectrum = r.spectrum
                notes.append(
                    (
                        i18n.text("{0} · {1} lines retained · {2} s covered").format(
                            f"{name}",
                            f"{int(spectrum.accepted.sum())}",
                            f"{spectrum.covered_seconds:.2f}",
                        )
                    )
                    if spectrum.accepted.any()
                    else (i18n.text("{0} · no qualified frequency").format(f"{name}"))
                )
            elif tab == 2 and r:
                if r.step and r.blocks is not None:
                    notes.append(
                        i18n.text("{0} · maximum dispersion {1}").format(
                            f"{name}", f"{np.ptp(r.blocks, axis=0).max():.3f}"
                        )
                    )
                else:
                    notes.append(f"{name} · {REASONS[r.refusal]}")
        self.info.setText("   ".join(notes))

    def update_buttons(self, index):
        if index < 0:
            return
        _, analysis, i = self.entries[index]
        self.open_peak.setEnabled(analysis.axes[i].trace is not None)
        self.inspect.setEnabled(analysis.axes[i].response is not None)
        if self.solo.isChecked():
            self.redraw()

    def jump(self):
        _, analysis, i = self.entries[self.source.currentIndex()]
        trace = analysis.axes[i].trace
        metrics = analysis.axes[i].metrics
        if trace and metrics:
            self.peak_frame = metrics.peak_frame
            self.target = i, trace.first, trace.first + len(trace.time_ms)
            self.accept()

    def details(self):
        _, analysis, i = self.entries[self.source.currentIndex()]
        dialog = ResponseDialog(self, analysis)
        dialog.axis.setCurrentIndex(i)
        if dialog.exec() and dialog.target:
            self.target = dialog.target
            self.accept()
        dialog.deleteLater()
