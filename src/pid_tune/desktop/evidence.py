"""Read-only, source-linked measurements for future Advisor rules."""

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
)

from pid_tune import i18n

from ..analysis.tracking import Tracking
from .comparison import AXES, conditions
from .response import REASONS, label

METRICS = {
    "error_rms": i18n.text("RMS error"),
    "term_rms": i18n.text("RMS of the term"),
    "rebound": i18n.text("Median rebound"),
    "i_delta": i18n.text("Median", context="evidence"),
    "i_return": i18n.text("Median-range I at +100 ms"),
    "d_peak": i18n.text("Median peak D at stops"),
    "d_power": i18n.text("D power 100–400 Hz"),
    "f_peak": i18n.text("Median F peak at onset"),
    "attack_error": i18n.text("Median of mean onset errors"),
    "rc_median": i18n.text("Median interval between variations RC"),
    "rc_p95": i18n.text("P95 of intervals between variations RC"),
    "rssi_min": i18n.text("Minimum logged RSSI"),
}
BASES = {
    "pairs": i18n.text("pairs"),
    "intervals": i18n.text("intervals"),
    "windows": i18n.text("windows"),
    "stop": i18n.text("stops"),
    "attack": i18n.text("onsets"),
    "drift": i18n.text("episodes"),
}
LIMITS = {
    "rc_not_packets": i18n.text(
        "The intervals depend on maneuvers and smoothing. They do not measure the radio rate or packet losses."
    ),
    "rc_cuts": i18n.text("Intervals passing through a cutoff or exclusion excluded."),
    "missing_rc": i18n.text("RC command absent."),
    "invalid_rc": i18n.text("No valid RC pair."),
    "constant_rc": i18n.text("Constant RC control on the selected pairs."),
    "few_changes": i18n.text(
        "Two successive variations over a continuous range are required."
    ),
    "missing_rssi": i18n.text("Missing RSSI."),
    "invalid_rssi": i18n.text("RSSI not available on RC pairs."),
    "missing_rxSignalReceived": i18n.text("Absence of receipt."),
    "missing_rxFlightChannelsValid": i18n.text("Validity of unknown channels."),
    "term_absent": i18n.text("Term missing from the log."),
    "term_zero": i18n.text("Term measured at zero."),
    "term_invalid": i18n.text("Term without valid pair."),
    "partial_term": i18n.text("Partial coverage of term."),
    "partial_cases": i18n.text("Some cases are incomplete or rejected."),
    "ff_disabled": i18n.text("Weight F set to zero."),
    "unknown_i_limit": i18n.text("Limit I unknown."),
    "filter_delay": i18n.text(
        "Filters can delay D. Noise and bounce carry on different windows."
    ),
    "missing_parameter": i18n.text("Unknown main setting."),
    "no_primary": i18n.text("Main measure unavailable."),
    "no_counterpart": i18n.text("Counterpart not available."),
}
STATES = {
    "missing": "absent",
    "unsupported": i18n.text("not supported"),
    "ambiguous": "ambigu",
    "invalid": i18n.text("invalid"),
    "disabled": i18n.text("deactivated"),
}


class EvidenceDialog(QDialog):
    def __init__(self, parent, analysis: Tracking, session: dict):
        super().__init__(parent)
        self.analysis = analysis
        self.setWindowTitle(i18n.text("Measures for the Tuning Advisor"))
        self.resize(930, 560)
        self.target: tuple[int, int, int] | None = None
        self.preset = 0
        layout = QVBoxLayout(self)
        header = label()
        header.setText(
            i18n.text("{0} · session {1} · {2} · Free Acro\n{3}").format(
                f"{session.get('file', '')}",
                f"{session['index']}",
                f"{session.get('family', '')}",
                f"{conditions(analysis)}",
            )
        )
        layout.addWidget(header)
        controls = QHBoxLayout()
        self.axis = QComboBox()
        self.axis.addItems(AXES)
        self.family = QComboBox()
        self.family.addItems(
            [
                i18n.text("P · tracking"),
                i18n.text("I · persistent error"),
                i18n.text("D · damping"),
                "F · feedforward",
                i18n.text("Radio · commands"),
            ]
        )
        controls.addWidget(self.axis)
        controls.addWidget(self.family, 1)
        layout.addLayout(controls)
        self.coverage = label()
        layout.addWidget(self.coverage)
        self.parameters = label()
        layout.addWidget(self.parameters)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            [
                i18n.text("Role"),
                i18n.text("Measurement"),
                i18n.text("Value"),
                i18n.text("Retained / candidates"),
            ]
        )
        self.table.verticalHeader().hide()
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        self.limits = label()
        layout.addWidget(self.limits)
        self.origin = label()
        layout.addWidget(self.origin)
        row = QHBoxLayout()
        row.addWidget(QLabel(i18n.text("Source range")))
        self.range_number = QSpinBox()
        row.addWidget(self.range_number)
        self.frames = QLabel()
        row.addWidget(self.frames, 1)
        self.open_button = QPushButton(i18n.text("Open in Curves"))
        row.addWidget(self.open_button)
        self.open_button.clicked.connect(self.jump)
        close = QPushButton(i18n.text("Close"))
        close.clicked.connect(self.reject)
        row.addWidget(close)
        layout.addLayout(row)
        layout.addWidget(
            QLabel(
                i18n.text(
                    "Descriptive observations · Numbers may differ between measures. No adjustment advice."
                )
            )
        )
        self.axis.currentIndexChanged.connect(self.refresh)
        self.family.currentIndexChanged.connect(self.refresh)
        self.table.currentCellChanged.connect(self.select)
        self.range_number.valueChanged.connect(self.update_frames)
        self.refresh()

    def refresh(self):
        axis = self.analysis.axes[self.axis.currentIndex()]
        self.table.setRowCount(0)
        self.parameters.clear()
        facts = axis.frequency_facts
        self.coverage.clear()
        self.coverage.setToolTip("")
        if facts:
            bands = [
                f"{a:.2f}–{b:.2f}" if a != b else f"{a:.2f}" for a, b in facts.bands
            ]
            self.coverage.setText(
                (
                    i18n.text("Welch · {0} windows · bands in Hz · ").format(
                        f"{facts.windows}"
                    )
                )
                + (" / ".join(bands[:4]) or i18n.text("none"))
                + (" …" if len(bands) > 4 else "")
                + i18n.text(" · no cutoff recommendation")
            )
            self.coverage.setToolTip(
                "\n".join(
                    [
                        (
                            i18n.text(
                                "Resolution {0} Hz · power threshold {1} (°/s)²/Hz · timing rejections {2}"
                            ).format(
                                f"{facts.resolution_hz:.2f}",
                                f"{facts.input_floor:.3g}",
                                f"{facts.clock_rejections}",
                            )
                        ),
                        *bands,
                        *(
                            f"{a:.2f}–{b:.2f} Hz · {REASONS.get(reason, reason)}"
                            for a, b, reason in facts.exclusions
                        ),
                    ]
                )
            )
        if not axis.evidence:
            self.limits.setText(
                i18n.text(
                    "Tracking not available for this axis. See the pattern in PID Tracking."
                )
            )
            self.select(-1)
            return
        evidence = axis.evidence[self.family.currentIndex()]
        settings = []
        for p in evidence.parameters:
            unit = "" if p.unit == "raw" else " " + p.unit.replace("deg", "°")
            value = (
                f"{p.value}{unit}"
                if p.value is not None
                else STATES.get(p.state, p.state)
            )
            settings.append(f"{p.key} = {value}")
        self.parameters.setText("   ·   ".join(settings))
        self.limits.setText(" ".join(LIMITS[k] for k in evidence.limits))
        self.measures = (evidence.primary, evidence.counterpart, *evidence.context)
        self.table.setRowCount(len(self.measures))
        for i, m in enumerate(self.measures):
            values = [
                i18n.text("Measurement")
                if i == 0
                else i18n.text("Trade-off")
                if i == 1
                else i18n.text("Background"),
                METRICS[m.key],
                "—"
                if m.value is None
                else (
                    f"{m.value:.5g} {m.unit.replace('deg', '°').replace('raw', i18n.text('raw'))}"
                ),
                f"{m.count} / {m.eligible} {BASES[m.basis]}",
            ]
            for j, text in enumerate(values):
                self.table.setItem(i, j, QTableWidgetItem(text))
        self.table.resizeColumnsToContents()
        self.table.setCurrentCell(0, 0)

    def select(self, row):
        self.measure = self.measures[row] if row >= 0 else None
        m = self.measure
        n = len(m.ranges) if m else 0
        self.range_number.setEnabled(bool(n))
        self.open_button.setEnabled(bool(n))
        self.range_number.setRange(int(n > 0), n)
        self.range_number.setValue(
            m.nearest + 1 if m and m.nearest is not None else int(n > 0)
        )
        self.range_number.setSuffix(f" / {n}")
        if m:
            axis = self.analysis.axes[self.axis.currentIndex()]
            evidence = axis.evidence[self.family.currentIndex()]
            self.origin.setText(
                f"{evidence.method} · {axis.axis}.{evidence.target}.{m.key} · {', '.join(m.fields)}"
            )
        else:
            self.origin.clear()
        self.update_frames()

    def update_frames(self):
        self.frames.clear()
        if self.range_number.value() and self.measure:
            first, stop = self.measure.ranges[self.range_number.value() - 1]
            suffix = (
                i18n.text(" · nearest value")
                if self.measure.nearest == self.range_number.value() - 1
                else ""
            )
            self.frames.setText(
                i18n.text("Frames {0} to {1}{2}").format(
                    f"{first}", f"{stop - 1}", f"{suffix}"
                )
            )

    def jump(self):
        if self.measure and self.range_number.value():
            first, stop = self.measure.ranges[self.range_number.value() - 1]
            self.target = self.axis.currentIndex(), int(first), int(stop)
            key = self.measure.key
            if key in ("rc_median", "rc_p95", "rssi_min"):
                self.preset = 4
            elif key == "d_power":
                self.preset = 3
            elif key in ("i_delta", "i_return", "f_peak", "d_peak", "term_rms"):
                self.preset = 1
            self.accept()
