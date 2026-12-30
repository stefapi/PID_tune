"""Native comparison of independent selections in the current import batch."""

import numpy as np
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..analysis.multiflight import Selection, compare, delta
from ..blackbox.settings import AXES
from .configuration import ConfigurationDialog, signed, title
from .maneuvers import table
from .response import REASONS, label
from .series import COLORS, Curves, Series
from .spectral_colors import db
from .stop_response import fill
from .witnesses import WitnessDialog

PALETTE = (*COLORS, "#fa8197")


class Worker(QThread):
    def __init__(self, cache, picks, axis, band):
        super().__init__()
        self.args = (cache, picks, axis, *band)
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = compare(*self.args, cancelled=self.isInterruptionRequested)
        except InterruptedError:
            self.error = i18n.text("Comparison cancelled")
        except (ValueError, OSError, KeyError) as exc:
            self.error = str(exc)


def metrics(r):
    s = r.response.step
    return (
        r.metrics.rms,
        r.metrics.p95_abs,
        r.band_rms,
        r.band_db,
        s.rise_ms if s else None,
        s.overshoot_pct if s else None,
        s.settling_ms if s else None,
    )


def cell(a, b, relative, is_ref):
    if b is None:
        return "—"
    text = f"{b:.5g}"
    if is_ref:
        return text
    diff, pct = delta(a, b, relative)
    if diff is None:
        return text + "   (Δ —)"
    return (
        text
        + "   ("
        + signed(diff)
        + (f" · {pct:+.1f} %" if pct is not None else "")
        + ")"
    )


class MultiDialog(QDialog):
    pairs_changed = Signal()
    open_stop = Signal(object)
    open_proof = Signal(object)

    def __init__(self, parent, cache, flights, active):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Compare flights · Free Acro"))
        self.resize(1150, 815)
        self.cache = cache
        self.flights = flights
        self.worker = None
        self.result = None
        self.palette = {}
        layout = QVBoxLayout(self)
        self.controls = QWidget()
        controls = QVBoxLayout(self.controls)
        controls.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.controls)
        self.sessions = table(
            [
                i18n.text("Include"),
                i18n.text("File · session · machine"),
                i18n.text("Start(s)"),
                i18n.text("Excluded end (s)"),
                i18n.text("Sample rate"),
                i18n.text("Profile confirmed", context="multiflight"),
            ]
        )
        self.sessions.setRowCount(len(flights))
        self.sessions.setMaximumHeight(176)
        self.sessions.setMinimumHeight(113)

        for j, width in ((0, 86), (2, 145), (3, 145), (4, 115), (5, 175)):
            self.sessions.horizontalHeader().setSectionResizeMode(
                j, QHeaderView.ResizeMode.Interactive
            )
            self.sessions.setColumnWidth(j, width)
        controls.addWidget(self.sessions)
        self.checks = []
        self.ranges = []
        initial = [active, next(i for i in range(len(flights)) if i != active)]
        for i, f in enumerate(flights):
            s = f.log
            check = QCheckBox(str(i + 1))
            check.setChecked(i in initial)
            self.checks.append(check)
            self.sessions.setCellWidget(i, 0, check)
            rate = s.get("measured_hz")
            for j, text in (
                (1, title(f)),
                (
                    4,
                    f"{rate:g} Hz"
                    if rate
                    else i18n.text("Unknown", context="multiflight"),
                ),
                (
                    5,
                    f"{f.snapshot.name} · {f.uid[:8]}"
                    if f.uid and f.snapshot
                    else i18n.text("Not confirmed"),
                ),
            ):
                tag = QLabel(text)
                tag.setTextFormat(Qt.TextFormat.PlainText)
                tag.setToolTip(text)
                self.sessions.setCellWidget(i, j, tag)
            ends = []
            for j in (2, 3):
                spin = QDoubleSpinBox()
                spin.setDecimals(6)
                spin.setMaximum(max(0, (s["last_us"] - s["first_us"] + 1) / 1e6))
                spin.setKeyboardTracking(False)
                spin.setValue(0 if j == 2 else spin.maximum())
                spin.valueChanged.connect(self.invalidate)
                self.sessions.setCellWidget(i, j, spin)
                ends.append(spin)
            self.ranges.append(ends)
            check.toggled.connect(self.selection_changed)
        row = QHBoxLayout()
        controls.addLayout(row)
        self.reference = QComboBox()
        self.reference.currentIndexChanged.connect(self.draw)
        self.axis = QComboBox()
        self.axis.addItems(
            [
                i18n.text("Roll"),
                i18n.text("Pitch"),
                i18n.text("Yaw"),
            ]
        )
        self.axis.currentIndexChanged.connect(self.invalidate)
        self.band = []
        row.addWidget(QLabel(i18n.text("Reference A")))
        row.addWidget(self.reference)
        row.addWidget(self.axis)
        row.addWidget(QLabel(i18n.text("Gyro band")))
        for value in (20, 500):
            box = QSpinBox()
            box.setRange(1, 50000)
            box.setSuffix(" Hz")
            box.setValue(value)
            box.valueChanged.connect(self.invalidate)
            row.addWidget(box)
            self.band.append(box)
        row.addStretch()
        self.checks_button = QPushButton(i18n.text("Before/after..."))
        self.checks_button.clicked.connect(self.open_checks)
        row.addWidget(self.checks_button)
        self.gestures = QPushButton(i18n.text("Maneuvers…"))
        self.gestures.clicked.connect(self.show_gestures)
        row.addWidget(self.gestures)
        self.settings = QPushButton(i18n.text("Settings..."))
        self.settings.clicked.connect(self.show_settings)
        row.addWidget(self.settings)
        self.run = QPushButton(i18n.text("Compare"))
        self.run.setObjectName("primary")
        self.run.clicked.connect(self.start)
        row.addWidget(self.run)
        self.warning = label()
        layout.addWidget(self.warning)
        self.info = label()
        layout.addWidget(self.info)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 2)
        self.psd = Curves()
        self.transfer = Curves()
        self.step = Curves()
        self.peaks = Curves()
        self.coverage = table(
            [
                i18n.text("Flight"),
                i18n.text("Duration", context="multiflight"),
                i18n.text("Accepted Hann windows"),
                i18n.text("Excluded", context="multiflight"),
                "Welch",
                i18n.text("Valid lines"),
                i18n.text("Level"),
            ]
        )
        self.coverage.horizontalHeader().setSectionResizeMode(
            6, QHeaderView.ResizeMode.Interactive
        )
        self.coverage.setColumnWidth(6, 295)
        for widget, name in (
            (self.psd, i18n.text("Gyro spectra")),
            (self.transfer, i18n.text("Welch transfer function")),
            (self.step, i18n.text("Wiener step")),
            (self.peaks, i18n.text("Measured peaks")),
            (self.coverage, i18n.text("Coverage and refusal")),
        ):
            self.tabs.addTab(widget, name)
        self.common = QCheckBox(i18n.text("Common frequencies"))
        self.tabs.setCornerWidget(self.common)
        self.common.toggled.connect(self.draw)
        self.tabs.currentChanged.connect(self.describe)
        self.note = label()
        layout.addWidget(self.note)
        self.grid = table([i18n.text("Indicator")])
        self.grid.setMinimumHeight(146)
        layout.addWidget(self.grid, 1)
        self.selection_changed()
        self.reference.setCurrentIndex(self.reference.findData(active))

    def refresh_profiles(self, flights):
        if all(
            (a.uid, a.revision) == (b.uid, b.revision)
            for a, b in zip(self.flights, flights, strict=True)
        ):
            return
        self.flights = flights
        for i, f in enumerate(flights):
            tag = self.sessions.cellWidget(i, 5)
            tag.setText(
                f"{f.snapshot.name} · {f.uid[:8]}"
                if f.uid and f.snapshot
                else i18n.text("Not confirmed")
            )
            tag.setToolTip(tag.text())
        self.update_warning()

    def selection_changed(self):
        self.invalidate()
        self.selected = [i for i, c in enumerate(self.checks) if c.isChecked()]
        ref = self.reference.currentData()
        self.reference.clear()
        free = [
            c for c in PALETTE if c not in [self.palette.get(i) for i in self.selected]
        ]
        for i, box in enumerate(self.checks):
            chosen = i in self.selected
            box.setEnabled(chosen or len(self.selected) < 4)
            for spin in self.ranges[i]:
                spin.setEnabled(chosen)
            if chosen:
                if i not in self.palette:
                    self.palette[i] = free.pop(0)
                self.reference.addItem((i18n.text("Flight {0}").format(f"{i + 1}")), i)
            box.setStyleSheet(
                f"color: {self.palette[i]}; font-weight: bold" if chosen else ""
            )
        self.palette = {i: self.palette[i] for i in self.selected}
        self.reference.setCurrentIndex(max(0, self.reference.findData(ref)))
        self.update_warning()

    def update_warning(self):
        ids = {self.flights[i].uid for i in self.selected}
        warning = (
            i18n.text("Incomplete selection")
            if len(self.selected) < 2
            else i18n.text("Separate drones")
            if len(ids - {None}) > 1
            else i18n.text("Identity not confirmed")
            if None in ids
            else i18n.text("Same profile confirmed")
        )
        self.warning.setText(
            warning
            + i18n.text(
                " · Descriptive comparison by throttle classes, without matching of maneuvers or motor speeds."
            )
        )
        self.run.setEnabled(len(self.selected) >= 2)
        self.checks_button.setEnabled(bool(self.selected))
        self.gestures.setEnabled(len(self.selected) >= 2)
        self.settings.setEnabled(len(self.selected) >= 2)

    def invalidate(self):
        self.result = None
        self.grid.setRowCount(0)
        self.grid.setColumnCount(1)
        self.coverage.setRowCount(0)
        self.note.clear()
        self.info.setText(
            i18n.text(
                "Select two to four sessions and adjust the ranges for each flight."
            )
        )
        for plot in (self.psd, self.transfer, self.step, self.peaks):
            plot.display([], (), "", i18n.text("Start comparison"))
        self.describe()

    def open_checks(self):
        from .checks import open_checks

        target = open_checks(
            self,
            self.cache,
            [self.flights[i].log for i in self.selected],
            self.flights[self.reference.currentData()].key,
            self.axis.currentIndex(),
        )

        if target:
            self.accept()
            self.open_proof.emit(target)

    def show_settings(self):
        d = ConfigurationDialog(
            self,
            [self.flights[i] for i in self.selected],
            self.flights[self.reference.currentData()],
        )
        d.exec()
        d.deleteLater()

    def picks(self):
        return [
            Selection(
                self.flights[i].log,
                *(round(spin.value() * 1e6) for spin in self.ranges[i]),
            )
            for i in self.selected
        ]

    def show_gestures(self):
        picks = self.picks()
        ranges = {p.key: p for p in picks}
        if len(ranges) != len(picks) or any(p.start_us >= p.stop_us for p in picks):
            self.info.setText(
                i18n.text("Select separate sessions and non-empty ranges.")
            )
            return
        session = self.flights[self.reference.currentData()].log
        d = WitnessDialog(
            self,
            self.cache,
            session,
            None,
            [p.session for p in picks],
            ranges=ranges,
            axis=AXES[self.axis.currentIndex()],
        )
        d.pairs_changed.connect(self.pairs_changed)
        if d.exec() and d.target:
            self.accept()
            self.open_stop.emit(d.target[1])
        d.deleteLater()

    def start(self):
        if self.worker:
            return
        self.invalidate()
        picks = self.picks()
        self.controls.setEnabled(False)
        self.info.setText(
            i18n.text("Calculation of common ranges, spectra and responses...")
        )
        self.worker = Worker(
            self.cache, picks, self.axis.currentIndex(), [s.value() for s in self.band]
        )
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def complete(self):
        job = self.worker
        if job is None or self.sender() is not job:
            return
        self.worker = None
        self.controls.setEnabled(True)
        self.result = job.result
        job.deleteLater()
        if job.error:
            self.info.setText(job.error)
        else:
            self.draw()

    def done(self, result):
        if self.worker:
            self.worker.requestInterruption()
            self.worker.wait()
            self.worker.deleteLater()
            self.worker = None
            self.controls.setEnabled(True)
            self.invalidate()
        super().done(result)

    def describe(self):
        tab = self.tabs.currentIndex()
        self.common.setVisible(tab == 1)
        c = self.result
        if not c:
            return
        available = sum(bool(r.response.step) for r in c.results)
        self.note.setText(
            (
                i18n.text(
                    "Hann ≈ 250 ms · 50% overlap · Mean power with equal weighting per bin · dB ref. 1 (°/s)²/Hz."
                ),
                (
                    i18n.text(
                        "{0} common frequencies between 5 and 100 Hz · preserved gaps · complex interpolation between valid neighbours only."
                    ).format(f"{np.isfinite(c.transfer[0]).sum()}")
                ),
                (
                    i18n.text(
                        "{0}/{1} · time relative to the unit level · see Coverage and refusal."
                    ).format(f"{available}", f"{len(c.results)}")
                ),
                i18n.text(
                    "Setpoint, gyro and error in °/s · time relative to the error peak specific to each flight. The maneuvers may differ."
                ),
                i18n.text(
                    "Duration excludes overlap. Hover over accepted Hann windows for counts by bin. Timing, signal or throttle issues can exclude windows."
                ),
            )[tab]
        )

    def draw(self):
        c = self.result
        if not c or self.reference.currentData() not in self.selected:
            return
        ref = self.selected.index(self.reference.currentData())
        colors = [self.palette[i] for i in self.selected]
        names = [
            (i18n.text("Flight {0}").format(f"{i + 1}")) + (" · A" if j == ref else "")
            for j, i in enumerate(self.selected)
        ]
        classes = ", ".join(f"{k * 10}–{k * 10 + 10}" for k in c.gas)
        self.info.setText(
            i18n.text(
                "Common throttle (%) · {0}    |    Band {1}–{2} Hz    |    Value (difference from A · relative change)"
            ).format(f"{classes}", f"{c.edges[0]:g}", f"{c.edges[-1]:g}")
        )
        lines = []
        native = []
        max_hz = 10.0
        steps = []
        peaks = []
        rows = []
        for j, r in enumerate(c.results):
            color = colors[j]
            lines.append(
                Series((c.edges[1:] + c.edges[:-1]) / 2, (db(r.density),), color)
            )
            t = r.trace
            peaks.append(
                Series(t.time_ms, (t.target, t.gyro, t.target - t.gyro), color)
            )
            response = r.response
            s = response.spectrum
            if self.common.isChecked():
                freq, h = c.frequency, c.transfer[j]
            else:
                mask = (s.frequency >= 5) & (s.frequency <= 100)
                freq, h = s.frequency[mask], s.transfer[mask]
            if np.isfinite(h).any():
                end = int(np.flatnonzero(np.isfinite(h))[-1]) + 1
                max_hz = max(max_hz, float(freq[end - 1]) * 1.05)
                native.append(
                    Series(
                        freq[:end], (abs(h[:end]), np.angle(h[:end], deg=True)), color
                    )
                )
            if response.step:
                steps.append(
                    Series(
                        np.arange(len(response.curve)) * 1000 / s.rate,
                        (response.curve,),
                        color,
                        response.blocks,
                    )
                )
            rows.append(
                [
                    names[j],
                    f"{r.metrics.duration_us / 1e6:.3f} s",
                    str(r.windows),
                    str(r.excluded),
                    f"{len(s.starts)} × {s.size / s.rate * 1000:.1f} ms",
                    str(s.accepted.sum()),
                    REASONS.get(response.refusal, i18n.text("Qualified")),
                ]
            )
        self.psd.display(lines, ("PSD dB",), "Hz", "", bounds=(c.edges[0], c.edges[-1]))
        self.transfer.display(
            native,
            (i18n.text("Gain"), i18n.text("Phase °")),
            "Hz",
            i18n.text("No qualified frequency on this selection"),
            bounds=(5, min(100, max_hz)),
        )
        self.step.display(
            steps,
            (i18n.text("Response"),),
            "ms",
            i18n.text("No level qualified · see Coverage and refusal"),
        )
        self.peaks.display(
            peaks,
            (
                i18n.text("Setpoint"),
                i18n.text("Gyro"),
                i18n.text("Error"),
            ),
            "ms",
            "",
            bounds=(-100, 100),
        )
        fill(self.coverage, rows)
        self.coverage.resizeRowsToContents()
        grid = self.grid
        grid.setColumnCount(len(names) + 1)
        grid.setHorizontalHeaderLabels([i18n.text("Indicator"), *names])
        labels = [
            i18n.text("RMS error (°/s)"),
            i18n.text("Error P95 (°/s)"),
            i18n.text("Gyro band (°/s RMS)"),
            i18n.text("Band power (dB)"),
            i18n.text("Rise (ms)"),
            i18n.text("Overshoot (%)"),
            i18n.text("Stabilization (ms)"),
        ]
        fill(
            grid,
            [
                [
                    name,
                    *(
                        cell(values[ref], v, k not in (3, 5), j == ref)
                        for j, v in enumerate(values)
                    ),
                ]
                for k, (name, values) in enumerate(
                    zip(
                        labels,
                        zip(*(metrics(r) for r in c.results), strict=True),
                        strict=True,
                    )
                )
            ],
        )
        for j, color in enumerate(colors):
            self.coverage.item(j, 0).setForeground(QColor(color))
            self.coverage.item(j, 2).setToolTip(
                "\n".join(
                    (
                        i18n.text("{0}–{1} % · {2} windows").format(
                            f"{k * 10}", f"{k * 10 + 10}", f"{n}"
                        )
                    )
                    for k, n in zip(c.gas, c.results[j].class_counts, strict=True)
                )
            )
            for k in range(grid.rowCount()):
                grid.item(k, j + 1).setForeground(QColor(color))
        self.describe()
