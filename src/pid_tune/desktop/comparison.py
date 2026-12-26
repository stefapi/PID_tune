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

from ..analysis.response import common_transfer
from ..analysis.tracking import Tracking
from .response import REASONS, ResponseDialog, label, plot_responses
from .series import COLORS, Curves, Series

AXES = ("Roulis", "Tangage", "Lacet")


def conditions(result: Tracking) -> str:
    f = result.filters
    direction = {
        "all": "tous sens",
        "positive": "positive",
        "negative": "négative",
        "zero": "nulle",
    }[f.direction]
    gas = "tous gaz" if not f.throttle else f"gaz {f.throttle[0]:g}–{f.throttle[1]:g} %"
    high = "∞" if isinf(f.amplitude_max) else f"{f.amplitude_max:g}"
    return f"{result.start_us / 1e6:.6f}–{result.end_us / 1e6:.6f} s · {gas} · consigne {direction} · amplitude {f.amplitude_min:g}–{high} °/s"


class ComparisonDialog(QDialog):
    def __init__(self, parent, current: Tracking, baseline: Tracking | None):
        super().__init__(parent)
        self.setWindowTitle("Superposition · Acro libre")
        self.resize(990, 680)
        self.peak_frame: int | None = None
        self.current = current
        self.baseline = baseline
        self.target: tuple[int, int, int] | None = None
        layout = QVBoxLayout(self)
        self.mode = QComboBox()
        self.mode.addItem("Trois axes · analyse actuelle")
        if baseline is not None and baseline is not current:
            self.mode.addItems([f"{name} · référence A et analyse B" for name in AXES])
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
        self.tabs.addTab(self.measured, "Pics mesurés · °/s")
        self.tabs.addTab(self.transfer, "Transfert de Welch")
        self.tabs.addTab(self.step, "Échelons reconstruits")
        layout.addWidget(self.tabs, 1)
        self.info = label()
        layout.addWidget(self.info)
        row = QHBoxLayout()
        self.source = QComboBox()
        row.addWidget(QLabel("Source"))
        row.addWidget(self.source, 1)
        self.solo = QCheckBox("Isoler la source")
        self.solo.toggled.connect(self.redraw)
        row.addWidget(self.solo)
        self.open_peak = QPushButton("Ouvrir le pic dans Courbes")
        self.open_peak.clicked.connect(self.jump)
        row.addWidget(self.open_peak)
        self.inspect = QPushButton("Détail Welch et Wiener…")
        self.inspect.clicked.connect(self.details)
        row.addWidget(self.inspect)
        close = QPushButton("Fermer")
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
            "Source",
            "Durée (s)",
            "RMS (°/s)",
            "Pic à (s)",
            "Fenêtres",
            "Fréq. retenues",
            "Montée (ms)",
            "Dép. (%)",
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
                        "Non observée" if v is None else f"{v:.2f}"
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
            ("Consigne", "Gyro", "Erreur"),
            "ms",
            "Aucun pic mesuré",
            bounds=(-100, 100),
        )
        plot_responses(self.transfer, self.step, responses)
        self.describe()

    def describe(self):
        tab = self.tabs.currentIndex()
        notes = []
        if tab == 0:
            notes.append(
                "Chaque série est centrée sur son propre maximum d’erreur absolue. Trames natives à ±100 ms dans la plage continue retenue. Les pics peuvent correspondre à des gestes différents."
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
                    f"Seule fréquence commune · {freq[0]:.3f} Hz."
                    if len(freq) == 1
                    else f"{len(freq)} fréquences qualifiées communes, sans interpolation."
                )
                if len(freq) > 1 and len(h) == 2:
                    distance = np.sqrt(np.mean(abs(h[1] - h[0]) ** 2))
                    notes.append(
                        f"Écart RMS complexe |Hᵦ − Hₐ| sur ces fréquences · {distance:.4g}."
                    )
            notes.append(
                "Les fréquences rejetées restent vides. Les gaz sont ceux du mélangeur."
            )
        else:
            notes.append(
                "Wiener · échelon unitaire expérimental. Les zones colorées couvrent les extrema de quatre blocs temporels."
            )
        for name, a, i in self.shown_entries:
            axis = a.axes[i]
            r = axis.response
            if not axis.metrics:
                notes.append(f"{name} · aucun suivi exploitable")
            elif tab and not r:
                notes.append(f"{name} · cadence indisponible")
            elif tab == 1 and r:
                spectrum = r.spectrum
                notes.append(
                    f"{name} · {int(spectrum.accepted.sum())} raies retenues · {spectrum.covered_seconds:.2f} s couvertes"
                    if spectrum.accepted.any()
                    else f"{name} · aucune fréquence qualifiée"
                )
            elif tab == 2 and r:
                if r.step and r.blocks is not None:
                    notes.append(
                        f"{name} · dispersion maximale {np.ptp(r.blocks, axis=0).max():.3f}"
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
