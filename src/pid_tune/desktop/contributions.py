"""Inspect measured PID terms and open the exact native samples behind a row."""

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from pid_tune import i18n

from ..analysis.contributions import Span
from ..analysis.tracking import Tracking

STATES = {
    "zero": i18n.text("None measured"),
    "active": i18n.text("Active"),
    "invalid": i18n.text("Without valid pair"),
    "absent": i18n.text("Absent"),
}
KINDS = {
    "attack": i18n.text("Onsets"),
    "stop": i18n.text("Stops"),
    "drift": i18n.text("Persistent errors"),
    "coupling": i18n.text("Coupling"),
}


def number(x):
    return "—" if x is None else f"{x:.2f}"


class ContributionsDialog(QDialog):
    def __init__(self, parent, analysis: Tracking, labels: dict[str, str]):
        super().__init__(parent)
        self.analysis = analysis
        self.labels = labels
        self.target: tuple[int, int, int] | None = None
        self.spans: list[Span] = []
        self.setWindowTitle(i18n.text("PID contributions and coupling"))
        self.resize(930, 640)
        layout = QVBoxLayout(self)
        self.axis = QComboBox()
        self.axis.addItems([labels[a.axis] for a in analysis.axes])
        layout.addWidget(self.axis)
        self.terms = self.table()
        self.terms.setFixedHeight(165)
        layout.addWidget(self.terms)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.kind = QComboBox()
        self.kind.addItems(list(KINDS.values()))
        layout.addWidget(self.kind)
        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.events = self.table()
        layout.addWidget(self.events, 1)
        buttons = QHBoxLayout()
        self.open_button = QPushButton(i18n.text("Open the range in Curves"))
        self.open_button.clicked.connect(self.jump)
        buttons.addWidget(self.open_button)
        close = QPushButton(i18n.text("Close"))
        close.clicked.connect(self.reject)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.events.cellDoubleClicked.connect(self.jump)
        self.axis.currentIndexChanged.connect(self.refresh)
        self.kind.currentIndexChanged.connect(self.refresh)
        self.refresh()

    @staticmethod
    def table():
        table = QTableWidget()
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.verticalHeader().hide()
        table.horizontalHeader().setStretchLastSection(True)
        return table

    @staticmethod
    def fill(table, headers, rows):
        table.setRowCount(len(rows))
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                table.setItem(i, j, QTableWidgetItem(value))
        table.resizeColumnsToContents()
        if rows:
            table.selectRow(0)

    def refresh(self):
        d = self.analysis.axes[self.axis.currentIndex()].contributions
        self.spans.clear()
        self.open_button.setEnabled(False)
        self.events.setRowCount(0)
        self.terms.setRowCount(0)
        self.note.clear()
        if d is None:
            self.summary.setText(
                i18n.text(
                    "Tracking not available on this axis. See the pattern in PID Tracking."
                )
            )
            return
        self.fill(
            self.terms,
            [
                i18n.text("Term"),
                i18n.text("Signal"),
                i18n.text("Duration (s)"),
                i18n.text("Raw RMS"),
                i18n.text("Raw signed peak"),
            ],
            [
                [
                    t.name,
                    STATES[t.state],
                    f"{t.duration_us / 1e6:.4f}",
                    number(t.rms),
                    number(t.peak),
                ]
                for t in d.terms
            ],
        )
        ff = (
            i18n.text("unknown")
            if d.ff_weight is None
            else (
                i18n.text("0 (deactivated)") if d.ff_weight == 0 else str(d.ff_weight)
            )
        )
        limit = (
            i18n.text("limit I unknown")
            if not d.i_limit
            else (
                i18n.text("≥ 95% ±{0} during {1} ms").format(
                    f"{d.i_limit}",
                    f"{number(d.near_limit_us / 1000 if d.near_limit_us is not None else None)}",
                )
            )
        )
        opposition = number(None if d.opposition is None else 100 * d.opposition)
        self.summary.setText(
            i18n.text(
                "Weight F configured · {0}    |    I · {1}\nD vs. acceleration · {2} % of time with gyro movement    |    D power 100–400 Hz · {3} units² ({4} windows)\n— measure not available. Filtering can shift D. These associations show no causal effect."
            ).format(
                f"{ff}",
                f"{limit}",
                f"{opposition}",
                f"{number(d.band_power)}",
                f"{d.windows}",
            )
        )
        kind = list(KINDS)[self.kind.currentIndex()]
        headers = [
            i18n.text("Start(s)"),
            i18n.text("Range (ms)"),
            i18n.text("Included frames"),
        ]
        rows = []

        def add(span, *values):
            self.spans.append(span)
            rows.append(
                [
                    f"{span.start_us / 1e6:.6f}",
                    number(span.duration_us / 1000),
                    f"{span.first}–{span.stop - 1}",
                    *map(number, values),
                ]
            )

        if kind == "coupling":
            headers += [
                i18n.text("Axis"),
                i18n.text("Setpoint RMS"),
                i18n.text("Main Gyro"),
                i18n.text("Secondary Gyro"),
                i18n.text("Ratio (%)"),
            ]
            note = i18n.text(
                "Setpoint ≥ 100 °/s for 50 ms, other axes ≤ 20% RMS in °/s. Masked ratio under 50 °/s of main gyro. Simultaneous commands excluded · {0} s."
            ).format(f"{d.simultaneous_us / 1000000.0:.3f}")
            if not d.isolation_available:
                note = i18n.text(
                    "The setpoint and qualified gyros of the three axes are necessary."
                )
            elif not d.transverse:
                note += i18n.text(" No isolated movement exploitable.")
            for t in d.transverse:
                add(
                    t.span,
                    t.command,
                    t.primary,
                    t.secondary,
                    None if t.ratio is None else t.ratio * 100,
                )
                rows[-1].insert(3, self.labels[t.axis])
        else:
            headers += [
                i18n.text("Maneuver (ms)"),
                i18n.text("Δ statement (°/s)"),
                i18n.text("Mean error (°/s)"),
            ]
            gestures = [g for g in d.gestures if g.kind == kind]
            if kind == "attack":
                headers += [i18n.text("Raw F peak")]
                active = sum(g.f_peak is not None and g.f_peak != 0 for g in gestures)
                zero = sum(g.f_peak == 0 for g in gestures)
                note = i18n.text(
                    "From ≤ 20 to ≥ 100 °/s in maximum 60 ms. {0} attacks, zero on {1}, unavailable on {2}."
                ).format(f"{active}", f"{zero}", f"{len(gestures) - active - zero}")
                for g in gestures:
                    add(g.span, g.transition_us / 1000, g.delta, g.error_mean, g.f_peak)
            elif kind == "stop":
                headers += [
                    i18n.text("Raw D peak"),
                    i18n.text("Rebound (°/s)"),
                ]
                note = i18n.text(
                    "From ≥ 100 to ≤ 20 °/s in 60 ms maximum. D-pick and transition error. Maximum inverse rebound during the next 50 ms to neutral."
                )
                for g in gestures:
                    add(
                        g.span,
                        g.transition_us / 1000,
                        g.delta,
                        g.error_mean,
                        g.d_peak,
                        g.rebound,
                    )
            else:
                headers += [
                    i18n.text("Raw ΔI"),
                    i18n.text("Distance I to +100 ms"),
                ]
                note = i18n.text(
                    "Error of the same sign ≥ 5 °/s in absolute value for at least 50 ms. The two deviations of I are relative to the beginning. The range includes the 100 ms tracking if available."
                )
                for g in gestures:
                    add(
                        g.span,
                        g.transition_us / 1000,
                        g.delta,
                        g.error_mean,
                        g.i_delta,
                        g.i_residual,
                    )
        self.note.setText(f"{len(rows)} {i18n.text('observations')} · {note}")
        self.fill(self.events, headers, rows)
        self.open_button.setEnabled(bool(rows))

    def jump(self):
        row = self.events.currentRow()
        if row >= 0:
            span = self.spans[row]
            self.target = self.axis.currentIndex(), span.first, span.stop
            self.accept()
