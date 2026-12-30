"""Recorded evidence and reviewed targets are deliberately shown separately."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHeaderView, QVBoxLayout, QWidget

from pid_tune import i18n

from ..advisor.filters import STAGES, envelope
from ..advisor.gains import KEYS
from ..advisor.multivol import audit
from ..advisor.uncertainty import MIN_UNITS, rebound_interval
from ..analysis.chain import chain
from .before_after import number
from .maneuvers import table
from .stop_response import fill
from .welcome import paragraph

STATUS = {
    "active": i18n.text("Active flight · not tested"),
    "duplicate": i18n.text("File already used"),
    "hardware": i18n.text("Different or unknown equipment"),
    "firmware": i18n.text("Firmware, board or sample rate"),
    "missing": i18n.text("Absence or inactive"),
    "multiple": i18n.text("Other modified settings"),
    "incomplete": i18n.text("Uncomparable configuration"),
    "dynamic": i18n.text("Unsupported filter"),
    "outside": i18n.text("Outside simulation limits"),
    "isolated": i18n.text("Only one change noted"),
    "repeat": i18n.text("Identical recorded settings"),
}


class RangePanel(QWidget):
    def __init__(self, history, view):
        super().__init__()
        self.active = history.active.key
        row = view.rows[view.grid.currentRow()]
        self.key = row.key
        self.axis = view.axis.currentData()
        self.parameter = (
            KEYS[self.key].format(axis=self.axis)
            if self.key in KEYS
            else self.key + "_static_hz"
        )
        self.flights = [f for f in history.flights if f.key in history.live]
        self.steps = audit(self.flights, self.active, self.parameter)
        self.view = view
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.grid = table(
            [
                i18n.text("Flight · Session"),
                i18n.text("Value"),
                i18n.text("Difference"),
                i18n.text("Maneuvers"),
                i18n.text("Comparison to active flight"),
            ]
        )
        self.grid.setShowGrid(False)
        self.grid.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.grid.setStyleSheet(
            "QTableWidget {selection-background-color:#1b2c45;} QTableWidget::item {border-bottom:1px solid #273547; padding:6px;}"
        )
        self.grid.horizontalHeader().setMinimumSectionSize(96)
        self.grid.setAccessibleName(
            i18n.text("Multivolt qualification of recorded values")
        )
        self.grid.verticalHeader().setDefaultSectionSize(42)
        for col in (1, 2, 3):
            self.grid.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        layout.addWidget(self.grid, 1)
        self.note = paragraph("")
        layout.addWidget(self.note)

    def draw(self, paired):
        base = self.steps[self.active].value
        rows = []
        repeated = []
        candidates = set()
        unit = " Hz" if self.key in STAGES else ""
        for f in self.flights:
            step = self.steps[f.key]
            stats = paired[f.key]
            value = step.value
            delta = (
                f"{value - base:+d}{unit}" if base and value and base != value else "—"
            )
            rows.append(
                (
                    f"{f.log['file']} · {f.log['index']}",
                    f"{value}{unit}" if value else "—",
                    delta,
                    str(stats.count),
                    STATUS[step.status],
                )
            )
            if stats.count and step.status == "repeat":
                repeated.append(stats.metrics[0])
            if stats.count and step.status == "isolated":
                candidates.add(value)
        fill(self.grid, rows)
        for i, f in enumerate(self.flights):
            if f.key == self.active:
                self.grid.setCurrentCell(i, 0)
            changes = self.steps[f.key].changes
            if changes:
                self.grid.item(i, 4).setToolTip(" · ".join(changes))
        notes = []
        if repeated:
            spread = [*repeated, paired[self.active].metrics[0]]
            notes.append(
                i18n.text(
                    "Median rebound with constant settings · {0} to {1} % on {2} files."
                ).format(
                    f"{number(min(spread))}", f"{number(max(spread))}", f"{len(spread)}"
                )
            )
            estimate = rebound_interval(self.steps, paired)
            if estimate.bounds:
                low, high = estimate.bounds
                notes.append(
                    i18n.text(
                        "Excluding the active flight, median rebound on common maneuvers across {0} files is {1} % (approximate 95% bootstrap interval {2} to {3} %)."
                    ).format(
                        estimate.count,
                        *(
                            i18n.decimal(f"{v:.4g}")
                            for v in (estimate.median, low, high)
                        ),
                    )
                )
            else:
                notes.append(
                    i18n.text(
                        "Bootstrap interval unavailable. At least {0} repeat files besides the active flight and distinct limits are required (n = {1})."
                    ).format(MIN_UNITS, estimate.count)
                )
        else:
            notes.append(i18n.text("No repetition comparable to constant settings."))
        if self.key in STAGES:
            stage = next(
                (s for s in chain(self.view.session).stages if s.key == self.key), None
            )
            if stage and stage.modeled:
                sim = envelope(stage)
                notes.append(
                    i18n.text(
                        "Simulation alone · {0} to {1} Hz. A target requires validated testing on all three axes."
                    ).format(f"{sim['lower']}", f"{sim['upper']}")
                )
            else:
                notes.append(
                    i18n.text(
                        "Simulation unavailable for a dynamic, inactive or unknown cutoff."
                    )
                )
        notes.append(
            i18n.text(
                "Each value requires at least two independent A/B pairs, one for calibration and one for validation. Active flight is excluded from these tests."
            )
        )
        self.note.setText(" ".join(notes))
        row = self.view.rows[self.view.grid.currentRow()]
        target = (
            i18n.text("No targets validated")
            if row.target == "—"
            else (i18n.text("Validated target · {0}").format(f"{row.target}"))
        )
        observed = (
            ", ".join(str(v) for v in sorted(candidates)) + unit
            if candidates
            else i18n.text("none")
        )
        return i18n.text(
            "{0}   ·   {1}\nValues tested with no other recorded change · {2}. Only common maneuvers are included."
        ).format(f"{target}", f"{self.parameter}", f"{observed}")
