"""Inspect a full session independently of the current Acro selection."""

import numpy as np
from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QPushButton,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
)

from pid_tune import i18n

from ..analysis.chirp import analyze_session, combine
from ..analysis.confrontation import prepare
from ..blackbox.settings import AXES
from .bode import BodeView
from .confrontation import Overlay
from .maneuvers import number, table
from .response import REASONS, label

REJECTIONS = {
    "firmware": i18n.text("Unverified firmware revision"),
    "debug": i18n.text("Missing CHIRP debug"),
    "phase": i18n.text("Excluded or inconsistent phase"),
    "axis": i18n.text("Ambiguous axis or unconfirmed excitation"),
    "clock": i18n.text("Invalid clock"),
    "break": i18n.text("Interruption"),
    "mode": i18n.text("Incompatible mode or reception"),
    "settings": i18n.text("Scanning settings or Nyquist incompatible"),
    "duration": i18n.text("Incomplete scan"),
    "channels": i18n.text("Signals or units absent"),
    "missing": i18n.text("Missing samples"),
    "few_windows": i18n.text("Insufficient windows"),
    "empty": i18n.text("No qualified bin"),
}
BINS = {
    **REASONS,
    "outside": i18n.text("Without useful scanning"),
    "null": i18n.text("Zero gain"),
    "intersection": i18n.text("Outside intersection"),
    "dispersion": i18n.text("Difference > 15 %"),
    "": i18n.text("Retained"),
}


class SweepThread(QThread):
    def __init__(self, cache, session, analysis) -> None:
        super().__init__()
        self.analysis = analysis
        self.options: dict = {}
        self.contexts: dict = {}
        self.cache = cache
        self.session = session
        self.results = ()
        self.error = ""

    def run(self):
        try:
            self.results = analyze_session(
                self.cache, self.session, self.isInterruptionRequested
            )
            if any(not q.reason for q in self.results):
                self.options, self.contexts = prepare(
                    self.cache,
                    self.session,
                    self.results,
                    self.analysis,
                    self.isInterruptionRequested,
                )
        except InterruptedError:
            self.error = i18n.text("Analysis canceled")
        except (ValueError, KeyError, OSError) as exc:
            self.error = str(exc)


class ChirpDialog(QDialog):
    def __init__(self, parent, explorer, labels, analysis=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(i18n.text("CHIRP · Repetition and frequency response"))
        self.resize(1020, 760)
        self.target = None
        self.labels = labels
        self.results = ()
        self.excluded: set[int] = set()
        self.current = None
        layout = QVBoxLayout(self)
        self.heading = label()
        self.heading.setObjectName("eyebrow")
        self.heading.setText(i18n.text("Searching for scans in the entire session..."))
        layout.addWidget(self.heading)
        self.sweeps = table(
            [
                i18n.text("Inferred axis"),
                i18n.text("Rep."),
                i18n.text("Start"),
                i18n.text("Duration s"),
                i18n.text("Range Hz"),
                i18n.text("Windows"),
                i18n.text("State"),
            ]
        )
        self.sweeps.horizontalHeader().setStretchLastSection(True)
        self.sweeps.currentCellChanged.connect(self.choose)
        layout.addWidget(self.sweeps, 2)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.mode = QComboBox()
        self.mode.addItems(
            [
                i18n.text("Selected repeat"),
                i18n.text("Repeatable reference of the axis"),
            ]
        )
        row.addWidget(self.mode)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.exclude = QPushButton(i18n.text("Exclude from reference"))
        self.exclude.clicked.connect(self.toggle)
        row.addWidget(self.exclude)
        row.addStretch()
        self.jump = QPushButton(i18n.text("Open analysis"))
        self.jump.clicked.connect(self.open_sweep)
        row.addWidget(self.jump)
        self.window_button = QPushButton(i18n.text("Open the dominant window"))
        self.window_button.clicked.connect(self.open_window)
        row.addWidget(self.window_button)
        for w in (self.mode, self.exclude, self.jump, self.window_button):
            w.setEnabled(False)
        self.info = label()
        layout.addWidget(self.info)
        self.tabs = QTabWidget()
        self.plot = BodeView()
        self.freq = table(
            [
                "Hz",
                i18n.text("Gain dB"),
                i18n.text("Phase °"),
                i18n.text("Coherence"),
                i18n.text("Delay ms"),
                i18n.text("Difference%"),
                i18n.text("Qualification"),
            ]
        )
        self.tabs.addTab(self.plot, "Bode · CHIRP")
        self.tabs.addTab(self.freq, i18n.text("Frequency"))
        self.options: dict = {}
        self.contexts: dict = {}
        self.overlay = Overlay(analysis, BINS)
        self.tabs.addTab(self.overlay, i18n.text("CHIRP and free flight"))
        self.overlay.selection.currentIndexChanged.connect(self.refresh)
        self.freq.currentCellChanged.connect(self.select_bin)
        self.tabs.currentChanged.connect(self.select_bin)
        layout.addWidget(self.tabs, 5)
        note = label()
        note.setObjectName("muted")
        note.setText(
            i18n.text(
                "Registered PID setpoint → filtered gyro · injection before the error calculation. The radio feedforward follows another path. Experimental reference without compensation of F or margin estimate."
            )
        )
        layout.addWidget(note)
        self.cancelled = False
        self.worker = SweepThread(explorer.cache, explorer.session, analysis)
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def reject(self):
        if self.worker:
            self.cancelled = True
            self.worker.requestInterruption()
            self.heading.setText(i18n.text("Cancellation..."))
            return
        super().reject()

    def complete(self):
        job = self.worker
        self.worker = None
        job.deleteLater()
        if self.cancelled:
            self.reject()
            return
        self.options, self.contexts = job.options, job.contexts
        self.results = job.results
        if not self.results:
            self.heading.setText(
                job.error or i18n.text("No CHIRP scans detected in this session.")
            )
            self.plot.display(None, i18n.text("No reference available"))
            return
        self.heading.setText(
            job.error
            or (
                i18n.text(
                    "Full session · {0} · axis inferred by the setpoint and verified by the debug phase · local exclusions"
                ).format(f"{len(self.results)}")
            )
        )
        self.sweeps.setRowCount(len(self.results))
        for i, s in enumerate(self.results):
            count = sum(q.axis == s.axis for q in self.results[: i + 1])
            span = f"{s.bounds[0]:.1f}–{s.bounds[1]:.1f}" if s.bounds else "—"
            for j, text in enumerate(
                (
                    self.labels.get(s.axis, i18n.text("Uncertain")),
                    str(count) if s.axis else "—",
                    number(s.start_us / 1e6, 3),
                    number(s.duration, 3),
                    span,
                    str(len(s.starts)) if s.starts is not None else "—",
                    REJECTIONS.get(s.reason, i18n.text("Included")),
                )
            ):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.sweeps.setItem(i, j, item)
        self.sweeps.setCurrentCell(0, 0)

    def choose(self, row, *_):
        if row < 0:
            return
        self.current = self.results[row]
        self.mode.setEnabled(not self.current.reason)
        self.jump.setEnabled(True)
        self.exclude.setEnabled(not self.current.reason)
        self.refresh()

    def toggle(self):
        row = self.sweeps.currentRow()
        self.excluded.symmetric_difference_update({row})
        item = self.sweeps.item(row, 6)
        item.setText(
            i18n.text("Excluded", context="chirp")
            if row in self.excluded
            else i18n.text("Included")
        )
        item.setToolTip(item.text())
        self.refresh()

    def refresh(self):
        s = self.current
        if not s:
            return
        self.exclude.setText(
            i18n.text("Reintegrate")
            if self.sweeps.currentRow() in self.excluded
            else i18n.text("Exclude from reference")
        )
        chosen = [
            q
            for i, q in enumerate(self.results)
            if q.axis == s.axis and not q.reason and i not in self.excluded
        ]
        ref = combine(chosen)
        combined = self.mode.currentIndex() == 1
        curve = ref.curve if combined and ref else None if combined else s.curve
        message = REJECTIONS.get(
            s.reason,
            i18n.text("Two compatible repeats are required"),
        )
        if s.reason:
            curve = None
        self.overlay.display(
            s.axis, curve, chosen if combined else [s], self.options, self.contexts
        )
        self.freq.setRowCount(0)
        self.window_button.setEnabled(False)
        self.plot.display(
            curve,
            message if curve is None else i18n.text("No common repeatable frequency"),
        )
        if not curve:
            self.info.setText(message)
            return
        spread = ref.disagreement if ref else np.full(len(curve.frequency), np.nan)
        valid = spread[np.isfinite(spread)]
        delta = (
            (
                i18n.text("median deviation {0} %").format(
                    f"{100 * np.median(valid):.1f}"
                )
            )
            if len(valid)
            else i18n.text("dispersal not available")
        )
        coverage = np.isfinite(curve.transfer).sum()
        self.info.setText(
            (
                i18n.text(
                    "{0} Repeats included · {1} · {2}/{3} lines retained · "
                ).format(
                    f"{len(chosen)}",
                    f"{delta}",
                    f"{coverage}",
                    f"{len(curve.frequency) - 1}",
                )
            )
            + (
                i18n.text("minimum coherence of repetitions")
                if combined
                else (
                    i18n.text(
                        "{0} windows rejected for timing errors on this passage"
                    ).format(f"{s.rejected}")
                )
            )
        )
        self.freq.setRowCount(len(curve.frequency) - 1)
        for i, f in enumerate(curve.frequency[1:], 1):
            for col, text in enumerate(
                (
                    number(f, 2),
                    number(curve.gain_db[i], 2),
                    number(curve.phase_deg[i]),
                    number(curve.coherence[i], 3),
                    number(curve.delay_ms[i], 3),
                    number(100 * spread[i]),
                    BINS[curve.reasons[i]],
                )
            ):
                cell = QTableWidgetItem(text)
                cell.setToolTip(text)
                self.freq.setItem(i - 1, col, cell)
        self.freq.setCurrentCell(0, 0)

    def select_bin(self, *_):
        s = self.current
        i = self.freq.currentRow() + 1
        self.window_button.setEnabled(False)
        if (
            not s
            or not i
            or self.tabs.currentIndex() != 1
            or self.mode.currentIndex()
            or s.power is None
        ):
            return
        weights = s.power[:, i]
        if weights.sum() > 0:
            k = int(weights.argmax())
            self.window_button.setEnabled(True)
            self.window_button.setToolTip(
                i18n.text("Frame {0} · {1} of input power").format(
                    f"{s.starts[k]}", f"{weights[k] / weights.sum():.1%}"
                )
            )

    def open_sweep(self):
        s = self.current
        self.target = (AXES.index(s.axis) if s.axis else None, s.first, s.stop)
        self.accept()

    def open_window(self):
        s = self.current
        k = s.power[:, self.freq.currentRow() + 1].argmax()
        start = int(s.starts[k])
        self.target = (AXES.index(s.axis), start, start + s.size)
        self.accept()
