"""Measure the explicitly selected Explorer range without blocking navigation."""

from math import inf
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..analysis.navigation import Selection
from ..analysis.tracking import Filters, Tracking, tracking
from .chirp import ChirpDialog
from .comparison import ComparisonDialog, conditions
from .contributions import ContributionsDialog
from .evidence import EvidenceDialog
from .explorer import Explorer
from .maneuvers import ManeuverDialog
from .response import ResponseDialog, reason

LABELS = {
    "roll": i18n.text("Roll"),
    "pitch": i18n.text("Pitch"),
    "yaw": i18n.text("Yaw"),
}


class TrackingThread(QThread):
    def __init__(self, cache: Path, session: dict, reference: str, filters: Filters):
        super().__init__()
        self.cache = cache
        self.session = session
        self.reference = reference
        self.filters = filters
        self.result: Tracking | None = None
        self.error = ""

    def run(self):
        try:
            self.result = tracking(
                self.cache,
                self.session,
                self.reference,
                self.filters,
                self.isInterruptionRequested,
            )
        except InterruptedError:
            self.error = i18n.text("Analysis canceled")
        except (OSError, ValueError, KeyError) as exc:
            self.error = i18n.text("Analysis impossible · {0}").format(f"{exc}")


def text_label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class TrackingPanel(QWidget):
    finished = Signal()
    open_explorer = Signal()

    def __init__(self, explorer: Explorer):
        super().__init__()
        self.explorer = explorer
        self.worker: TrackingThread | None = None
        self.result: Tracking | None = None
        layout = QVBoxLayout(self)
        self.chirp = QPushButton(i18n.text("CHIRP · session..."))
        self.chirp.clicked.connect(self.open_chirp)
        self.preview = text_label()
        self.preview.setObjectName("eyebrow")
        heading = QHBoxLayout()
        heading.addWidget(self.preview, 1)
        heading.addWidget(self.chirp)
        layout.addLayout(heading)
        self.inputs = QWidget()
        controls = QVBoxLayout(self.inputs)
        controls.setContentsMargins(0, 0, 0, 0)
        self.direction = QComboBox()
        self.direction.addItems(
            [
                i18n.text("Both directions"),
                i18n.text("Positive setpoint"),
                i18n.text("Negative setpoint"),
                i18n.text("Zero setpoint"),
            ]
        )
        self.direction.currentIndexChanged.connect(self.clear)
        self.bounds = []
        for title, unit, limit in (
            (i18n.text("Mixer throttle"), " %", 100),
            (i18n.text("Setpoint amplitude"), " °/s", 10000),
        ):
            row = QHBoxLayout()
            row.addWidget(QLabel(title))
            for prefix in ("Min  ", "Max  "):
                box = QDoubleSpinBox()
                box.setDecimals(1)
                box.setRange(0, limit)
                box.setPrefix(prefix)
                box.setSuffix(unit)
                box.setAccessibleName(title + " " + prefix)
                self.bounds.append(box)
                row.addWidget(box)
                box.valueChanged.connect(self.clear)
            controls.addLayout(row)
        self.bounds[3].setSpecialValueText(i18n.text("Without ceiling"))
        actions = QHBoxLayout()
        actions.addWidget(self.direction)
        reset = QPushButton(i18n.text("Reset"))
        reset.clicked.connect(self.reset_filters)
        actions.addWidget(reset)
        self.analyze = QPushButton(i18n.text("Analyze this range"))
        self.analyze.setObjectName("primary")
        self.analyze.clicked.connect(self.start)
        actions.addWidget(self.analyze)
        controls.addLayout(actions)
        layout.addWidget(self.inputs)
        self.status = text_label()
        layout.addWidget(self.status)
        self.table = QTableWidget(3, 8)
        self.table.setHorizontalHeaderLabels(
            [
                i18n.text("Axis"),
                i18n.text("Duration (s)"),
                i18n.text("Ranges", context="tracking"),
                "RMS",
                i18n.text("Median"),
                "P95",
                i18n.text("Average"),
                i18n.text("Signed peak"),
            ]
        )
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.cellClicked.connect(self.open_peak)
        self.table.cellActivated.connect(self.open_peak)
        layout.addWidget(self.table, 1)
        layout.addWidget(
            text_label(
                i18n.text(
                    "Error = setpoint − filtered gyro (°/s). Median and P95 use absolute error. Click an axis to inspect its largest deviation."
                )
            )
        )
        self.back = QPushButton(i18n.text("Review the analyzed range"))
        self.back.clicked.connect(self.restore)
        navigation = QHBoxLayout()
        navigation.addWidget(self.back)
        self.response = QPushButton(i18n.text("Welch and Wiener..."))
        self.response.clicked.connect(self.open_response)
        navigation.addWidget(self.response)
        self.gestures = QPushButton(i18n.text("Maneuvers…"))
        self.gestures.clicked.connect(self.open_gestures)
        navigation.addWidget(self.gestures)
        self.details = QPushButton(i18n.text("Contributions and coupling..."))
        self.details.clicked.connect(self.open_details)
        navigation.addWidget(self.details)
        layout.addLayout(navigation)
        self.baseline: Tracking | None = None
        row = QHBoxLayout()
        self.pin = QPushButton(i18n.text("Keep as A"))
        self.pin.clicked.connect(self.toggle_pin)
        row.addWidget(self.pin)
        self.reference_label = text_label()
        row.addWidget(self.reference_label, 1)
        self.proofs = QPushButton(i18n.text("Advisor measurements…"))
        self.proofs.clicked.connect(self.open_evidence)
        row.addWidget(self.proofs)
        self.compare = QPushButton(i18n.text("Overlay…"))
        self.compare.clicked.connect(self.open_comparison)
        row.addWidget(self.compare)
        layout.addLayout(row)
        explorer.plot.changed.connect(self.update_preview)
        self.reset_filters()

    def clear(self):
        self.result = None
        self.table.clearSpans()
        self.table.clearContents()
        self.back.setEnabled(False)
        self.response.setEnabled(False)
        self.gestures.setEnabled(False)
        self.details.setEnabled(False)
        self.compare.setEnabled(False)
        self.proofs.setEnabled(False)
        self.pin.setEnabled(self.baseline is not None)
        self.status.setText(
            i18n.text("Free Acro only · cuts and CHIRP passages are excluded.")
        )

    def reset_filters(self):
        self.direction.setCurrentIndex(0)
        for box, value in zip(self.bounds, (0, 100, 0, 0), strict=True):
            box.setValue(value)
        self.clear()

    def toggle_pin(self):
        self.baseline = None if self.baseline else self.result
        self.pin.setText(
            i18n.text("Release A") if self.baseline else i18n.text("Keep as A")
        )
        self.reference_label.setText(
            "A · " + conditions(self.baseline) if self.baseline else ""
        )
        self.pin.setEnabled(
            bool(
                self.baseline
                or (self.result and any(a.metrics for a in self.result.axes))
            )
        )

    def open_evidence(self):
        analysis = self.result
        if not analysis:
            return
        dialog = EvidenceDialog(self, analysis, self.explorer.session)
        dialog.axis.setCurrentIndex(
            next((i for i, a in enumerate(analysis.axes) if a.evidence), 0)
        )
        self.navigate(dialog, analysis)

    def open_comparison(self):
        analysis = self.result
        if not analysis:
            return
        dialog = ComparisonDialog(self, analysis, self.baseline)
        self.navigate(dialog, analysis)

    def bind(self):
        if self.baseline:
            self.toggle_pin()
        if self.worker:
            self.worker.requestInterruption()
        self.clear()
        if self.isVisible():
            self.prepare()

    def showEvent(self, event):
        self.prepare()

    def prepare(self):
        if self.explorer.pending:
            self.explorer.refresh()
        self.update_preview()

    def update_preview(self):
        plot = self.explorer.plot
        self.analyze.setEnabled(plot.traces is not None)
        if plot.traces is None:
            self.preview.setText(i18n.text("Curves not available"))
        elif plot.traces.by_time:
            self.preview.setText(
                i18n.text("PLOT RANGE   ·   {0} to {1} s").format(
                    f"{plot.start / 1000000.0:.6f}", f"{plot.end / 1000000.0:.6f}"
                )
            )
        else:
            self.preview.setText(i18n.text("Non monotone clock · analysis unavailable"))
            self.analyze.setEnabled(False)

    def start(self):
        ref = self.explorer.reference()
        if self.worker or not ref:
            return
        lo, hi, amin, amax = (box.value() for box in self.bounds)
        try:
            filters = Filters(
                amin,
                amax or inf,
                None if (lo, hi) == (0, 100) else (lo, hi),
                ("all", "positive", "negative", "zero")[self.direction.currentIndex()],
            )
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.clear()
        self.inputs.setEnabled(False)
        self.status.setText(i18n.text("Calculation of tracking errors..."))
        self.worker = TrackingThread(
            self.explorer.cache, self.explorer.session, ref, filters
        )
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def complete(self):
        worker = self.worker
        assert worker is not None
        self.worker = None
        worker.deleteLater()
        self.inputs.setEnabled(True)
        if self.explorer.session is worker.session:
            if worker.result:
                self.display(worker.result)
            else:
                self.status.setText(worker.error)
        self.finished.emit()

    def display(self, result: Tracking):
        self.result = result
        self.back.setEnabled(True)
        usable = any(a.metrics for a in result.axes)
        self.pin.setEnabled(usable or self.baseline is not None)
        self.compare.setEnabled(usable)
        self.proofs.setEnabled(usable)
        self.details.setEnabled(any(a.contributions for a in result.axes))
        # The detail view also explains missing channels on older logs.
        self.response.setEnabled(True)
        self.gestures.setEnabled(usable)
        self.status.setText(
            i18n.text(
                "Analysis of {0} to {1} s · {2} s of free Acro before filtering\nAvailable axes · tracking {3}/3 · Welch {4}/3 · Wiener {5}/3"
            ).format(
                f"{result.start_us / 1000000.0:.6f}",
                f"{result.end_us / 1000000.0:.6f}",
                f"{result.free_us / 1000000.0:.4f}",
                f"{sum(a.metrics is not None for a in result.axes)}",
                f"{sum(bool(a.response and a.response.spectrum.accepted.any()) for a in result.axes)}",
                f"{sum(bool(a.response and a.response.step) for a in result.axes)}",
            )
        )
        for i, axis in enumerate(result.axes):
            m = axis.metrics
            if m:
                values = [
                    LABELS[axis.axis],
                    f"{m.duration_us / 1e6:.4f}",
                    str(m.runs),
                    f"{m.rms:.2f}",
                    f"{m.median_abs:.2f}",
                    f"{m.p95_abs:.2f}",
                    f"{m.mean:+.2f}",
                    f"{m.peak_error:+.2f}",
                ]
                tip = i18n.text("{0} Frames · peak {1} s · frame {2}").format(
                    f"{m.frames}", f"{m.peak_us / 1000000.0:.6f}", f"{m.peak_frame}"
                )
            else:
                tip = " · ".join(map(reason, axis.blockers))
                values = [LABELS[axis.axis], tip]
                self.table.setSpan(i, 1, 1, 7)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(tip)
                self.table.setItem(i, column, item)

    def restore(self):
        if self.result:
            self.open_explorer.emit()
            self.explorer.restore(self.result.reference)

    def open_details(self):
        analysis = self.result
        if not analysis:
            return
        dialog = ContributionsDialog(self, analysis, LABELS)
        dialog.axis.setCurrentIndex(
            next((i for i, a in enumerate(analysis.axes) if a.contributions), 0)
        )
        self.navigate(dialog, analysis)

    def open_chirp(self):
        ex = self.explorer
        session = ex.session
        dialog = ChirpDialog(self, ex, LABELS, self.result)
        if dialog.exec() and dialog.target and ex.session is session:
            axis, start, end = dialog.target
            self.open_explorer.emit()
            data = ex.plot.traces
            if data:
                indices = range(3) if axis is None else (axis,)
                names = [
                    f"{name}[{i}]" for i in indices for name in ("setpoint", "gyroADC")
                ]
                names.append("debug[0]")
                if axis is not None:
                    names.append(f"axisF[{axis}]")
                ref = Selection(
                    int(data.x[start]),
                    int(data.x[end - 1]) + 1,
                    (),
                    axis or 0,
                    "CHIRP",
                    tuple(names),
                )
                ex.restore(ref.encode(data))
                ex.show_frames(start, end)
        dialog.deleteLater()

    def open_gestures(self):
        if self.result:
            self.navigate(ManeuverDialog(self, self.result, LABELS), self.result)

    def open_response(self):
        analysis = self.result
        if not analysis:
            return
        dialog = ResponseDialog(self, analysis)
        dialog.axis.setCurrentIndex(
            next((i for i, a in enumerate(analysis.axes) if a.response), 0)
        )
        self.navigate(dialog, analysis)

    def navigate(self, dialog, analysis: Tracking):
        if dialog.exec() and self.result is analysis and dialog.target:
            axis, start, end = dialog.target
            self.show_axis(
                axis, dialog.preset if isinstance(dialog, EvidenceDialog) else 0
            )
            self.explorer.plot.pins.clear()
            if isinstance(dialog, ComparisonDialog) and dialog.peak_frame is not None:
                self.explorer.plot.pins.append(dialog.peak_frame)
            self.explorer.show_frames(start, end)
        dialog.deleteLater()

    def show_axis(self, row: int, preset: int = 0):
        self.open_explorer.emit()
        ex = self.explorer
        with QSignalBlocker(ex.axis), QSignalBlocker(ex.view):
            ex.axis.setCurrentIndex(row)
            ex.view.setCurrentIndex(preset)
        ex.refresh()

    def open_peak(self, row: int, column: int):
        if not self.result:
            return
        m = self.result.axes[row].metrics
        if not m:
            return
        self.show_axis(row)
        ex = self.explorer
        if ex.plot.traces:
            ex.plot.pins = [m.peak_frame]
            ex.plot.set_range(
                max(self.result.start_us, m.peak_us - 300000),
                min(self.result.end_us, m.peak_us + 500000),
            )
