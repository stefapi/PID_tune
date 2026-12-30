"""Read-only review of the active personal calibration notebook."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..advisor.multivol import recorded_step
from ..advisor.personal import ROLES
from ..advisor.repeatability import follow_up, review, sensitivity
from ..advisor.uncertainty import pair_intervals
from .effects import Effects
from .flight_plan import FlightPlan, calibration_plan
from .maneuvers import table
from .navigation import caption
from .plan_flights import PlanFlights
from .ranking import TITLE, CalibrationRanking
from .sensitivity import Sensitivity
from .stop_response import fill
from .uncertainty import Uncertainty
from .welcome import paragraph
from .witnesses import AXIS_NAMES

METRICS = {
    "rebound": i18n.text("Rebound °/s ▼"),
    "error_rms": i18n.text("Error RMS °/s ▼"),
    "d_power": i18n.text("D power"),
    "margin_percent": i18n.text("Motor margin pts ↑"),
}
LABELS = {
    "missing": i18n.text("To be completed"),
    "adverse": i18n.text("Degradation"),
    "repeated": i18n.text("Reproduced gain"),
    "within": i18n.text("Within A/A variation"),
    "mixed": i18n.text("Irregular gain"),
}
ADVICE = {
    "adverse": i18n.text(
        "Observed degradation. Examine orange lines before proceeding."
    ),
    "missing": i18n.text("Incomplete summary. Keep your current settings."),
    "repeated": i18n.text(
        "Gain reproduced on the main criterion. No automatic target."
    ),
    "uncertain": i18n.text(
        "Gain not reproduced on all tests and axes. Keep your current settings."
    ),
}


def interval(values):
    if not values:
        return "—"
    return i18n.text(" to ").join(
        (i18n.decimal(f"{d:+.4g}")) for d in sorted({min(values), max(values)})
    )


class Balance(QDialog):
    def __init__(self, assistant):
        super().__init__(assistant)
        self.book = assistant.book
        self.imported = assistant.imported
        self.selection = None
        self.scope = assistant.scope.text()
        self.minimum = self.book.minimum or assistant.minimum.value()
        self.setWindowTitle(i18n.text("Calibration summary"))
        self.resize(1060, 740)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        layout.addWidget(
            caption(
                i18n.text("SETTINGS / PERSONAL CALIBRATION / SUMMARY"),
                "step",
            )
        )
        line = QHBoxLayout()
        line.addWidget(caption(assistant.scope.text(), "cardTitle"))
        line.addStretch()
        line.addWidget(caption(i18n.text("Observed value B"), "muted"))
        self.choice = QComboBox()
        self.choice.setAccessibleName(i18n.text("Observed value B"))
        for value in sorted(
            self.book.values("calibration") | self.book.values("validation")
        ):
            self.choice.addItem(str(value), value)
        if not self.choice.count():
            self.choice.addItem(i18n.text("None"))
            self.choice.setEnabled(False)
        line.addWidget(self.choice)
        layout.addLayout(line)
        self.verdict = paragraph("")
        self.verdict.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:12px; color:#e4edfa"
        )
        layout.addWidget(self.verdict)
        self.counts = paragraph("")
        layout.addWidget(self.counts)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        measures = QWidget()
        content = QVBoxLayout(measures)
        self.tabs.addTab(measures, i18n.text("Measurement deviations"))
        self.sensitivity = Sensitivity()
        self.tabs.addTab(self.sensitivity, i18n.text("Influence of flights"))
        self.finder = PlanFlights(self)
        self.tabs.addTab(
            self.finder,
            i18n.text("Find flights for this plan"),
        )
        self.uncertainty = Uncertainty()
        self.tabs.addTab(self.uncertainty, i18n.text("Confidence intervals"))
        self.effects = Effects(assistant, METRICS)
        self.tabs.addTab(self.effects, i18n.text("Useful gain"))
        self.ranking = CalibrationRanking(self)
        self.tabs.addTab(self.ranking, TITLE)
        self.tabs.currentChanged.connect(self.show_ranking)
        self.grid = table(
            [
                i18n.text("Axis"),
                i18n.text("Measurement"),
                i18n.text("A/A · absolute max"),
                i18n.text("Calibration B − A"),
                i18n.text("Validation B - A"),
                i18n.text("Playback"),
            ]
        )
        self.grid.verticalHeader().setDefaultSectionSize(35)
        self.grid.setAccessibleName(i18n.text("Comparison with natural variability"))
        content.addWidget(self.grid, 1)
        content.addWidget(
            paragraph(
                i18n.text(
                    "The first measurement of each axis is the main criterion. The arrows indicate the favorable direction. Ranges show the observed minimum and maximum. A gain must exceed the largest absolute deviation A/A in each test. Only one degradation beyond this deviation triggers an alert."
                )
            )
        )
        self.next_step = paragraph("")
        layout.addWidget(self.next_step)
        back = QPushButton(i18n.text("Back to the tests"))
        self.prepare = QPushButton(i18n.text("Prepare next flight"))
        self.prepare.setObjectName("primary")
        self.prepare.clicked.connect(self.open_plan)
        back.clicked.connect(self.accept)
        line = QHBoxLayout()
        line.addStretch()
        line.addWidget(back)
        line.addWidget(self.prepare)
        layout.addLayout(line)
        self.choice.currentIndexChanged.connect(self.draw)
        self.draw()

    def show_ranking(self):
        if self.tabs.currentWidget() is self.ranking:
            self.ranking.draw()

    def open_plan(self):
        dialog = FlightPlan(self, self.plan, comparison=True, title=self.prepare.text())
        dialog.exec()
        dialog.deleteLater()

    def draw(self):
        result = review(self.book, self.choice.currentData())
        alerts = [r for r in result.rows if r.status == "adverse"]
        axes = {r.axis for r in alerts}
        rows = sorted(result.rows, key=lambda r: r.axis not in axes)
        advice = ADVICE[result.status]
        if alerts:
            first = alerts[0]
            advice = f"{AXIS_NAMES[first.axis]} · {METRICS[first.metric].rsplit(' ', 1)[0]} — {advice}"
        trials = sensitivity(self.book, self.choice.currentData())
        if not alerts and any(t.status == "adverse" for t in trials):
            advice = i18n.text(
                "Fragile result · Degradation occurs when a pair is removed. See Flight influence before concluding."
            )
        elif result.status == "repeated" and any(t.unsupported for t in trials):
            advice = i18n.text(
                "Observed gain · One step is based on a single pair. See Flight influence before concluding."
            )
        self.verdict.setText(advice)
        self.grid.scrollToTop()
        a, b, c = result.counts
        self.counts.setText(
            i18n.text(
                "Pairs selected · Repetition A/A   {0}    · Calibration A/B   {1}    · Validation A/B   {2}    · Dismissed from the file   {3}"
            ).format(f"{a}", f"{b}", f"{c}", f"{self.book.stale}")
        )
        fill(
            self.grid,
            [
                [
                    AXIS_NAMES[r.axis],
                    METRICS[r.metric],
                    "—" if r.spread is None else (i18n.decimal(f"{r.spread:.4g}")),
                    interval(r.calibration),
                    interval(r.validation),
                    LABELS[r.status],
                ]
                for r in rows
            ],
        )
        for i, r in enumerate(rows):
            if r.primary:
                self.grid.item(i, 1).setForeground(QColor("#70acff"))
            if r.status == "adverse":
                self.grid.item(i, 5).setForeground(QColor("#ffc067"))
        step = follow_up(result, trials)
        self.plan = calibration_plan(
            self.book,
            self.scope,
            self.choice.currentData(),
            self.minimum,
            step,
            METRICS[step.alert.metric].rsplit(" ", 1)[0] if step.alert else None,
        )
        self.prepare.setText(
            i18n.text("View checks")
            if step.action in ("inspect", "fragile", "influence", "complete")
            else i18n.text("Prepare next flight")
        )
        if step.action == "repeat":
            text = i18n.text("Plan two flights with the reference settings.")
        elif step.action == "calibration":
            text = i18n.text("Add an A/B calibration with a single modified setting.")
        elif step.action == "validation":
            text = i18n.text(
                "Look for the same B value for validation on two other files."
            )
        else:
            text = self.plan.decision
        ref = self.book.reference
        if recorded_step(ref, ref, self.book.key).status != "repeat":
            self.prepare.setEnabled(False)
            text = i18n.text(
                "Check the reference configuration and setting before preparing a flight."
            )
        available = step.action in ROLES and self.prepare.isEnabled()
        self.tabs.setTabEnabled(2, available)
        if available:
            self.finder.draw(self.imported, step.action, self.choice.currentData())
        elif self.tabs.currentIndex() == 2:
            self.tabs.setCurrentIndex(0)
        self.next_step.setText(text)
        self.sensitivity.draw(trials, result, METRICS, LABELS)
        estimates = pair_intervals(self.book, self.choice.currentData())
        self.uncertainty.draw(estimates, rows, METRICS)
        self.effects.draw(rows, estimates)
