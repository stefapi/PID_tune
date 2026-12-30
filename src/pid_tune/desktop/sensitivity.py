"""Show which independent flight pairs influence the calibration review."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHeaderView, QVBoxLayout, QWidget

from pid_tune import i18n

from .maneuvers import table
from .stop_response import fill
from .welcome import paragraph
from .witnesses import AXIS_NAMES

ROLES = {
    "repeat": i18n.text("Repetition A/A"),
    "calibration": i18n.text("Calibration A/B"),
    "validation": i18n.text("Validation A/B"),
}
STATUS = {
    "repeated": i18n.text("Reproduced gain"),
    "adverse": i18n.text("Degradation"),
    "uncertain": i18n.text("Uncertain gain"),
    "missing": i18n.text("To be completed"),
}


def source(f):
    return f"{f['name']} · {f['index']}"


class Sensitivity(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(
            paragraph(
                i18n.text(
                    "Each line recalculates the summary without an entire pair, on all axes. Files remain saved. The verdict of the complete folder remains priority."
                )
            )
        )
        self.summary = paragraph("")
        self.summary.setStyleSheet(
            "background:#131c29; border-radius:8px; padding:10px; color:#e4edfa"
        )
        layout.addWidget(self.summary)
        self.grid = table(
            [
                i18n.text("Pair withdrawn"),
                i18n.text("First flight"),
                i18n.text("Second flight"),
                i18n.text("Without the pair"),
                i18n.text("Effect of removal"),
            ]
        )
        self.grid.setAccessibleName(
            i18n.text("Sensitivity of summary to withdrawal of each pair")
        )
        self.grid.verticalHeader().setDefaultSectionSize(40)
        self.grid.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        layout.addWidget(self.grid, 1)
        self.detail = paragraph("")
        layout.addWidget(self.detail)
        self.grid.currentCellChanged.connect(self.describe)

    def draw(self, trials, baseline, metrics, labels):
        self.metrics = metrics
        self.labels = labels
        self.trials = trials
        rows = []
        changed = unavailable = 0
        for trial in self.trials:
            if trial.unsupported:
                effect = i18n.text("Missing step")
                unavailable += 1
            elif trial.status != baseline.status:
                effect = i18n.text("Modified Verdict")
                changed += 1
            elif trial.changes:
                effect = i18n.text("Edited reading")
            else:
                effect = i18n.text("Same reading")
            rows.append(
                [
                    ROLES[trial.entry["role"]],
                    *map(source, trial.entry["files"]),
                    STATUS[trial.status],
                    effect,
                ]
            )
        self.grid.clearSelection()
        self.grid.setCurrentCell(-1, -1)
        fill(self.grid, rows)
        for i, trial in enumerate(self.trials):
            for j, f in enumerate(trial.entry["files"], 1):
                self.grid.item(i, j).setToolTip(f"{source(f)} · {f['sha'][:12]}")
            if trial.status == "adverse":
                self.grid.item(i, 3).setForeground(QColor("#ffc067"))
            if not trial.unsupported and trial.status != baseline.status:
                self.grid.item(i, 4).setForeground(QColor("#ffc067"))
        if not rows:
            text = i18n.text(
                "Complete the A/A repeat, calibration and validation of this value to examine their influence."
            )
            self.detail.clear()
        else:
            text = i18n.text(
                "Simulated withdrawals · {0}     Amended Verdict · {1}     Incomplete file after withdrawal · {2}"
            ).format(f"{len(rows)}", f"{changed}", f"{unavailable}")
            if unavailable:
                text += i18n.text(
                    "\nAt least two pairs per step are needed to keep every step after each removal."
                )
            elif not changed:
                text += i18n.text(
                    "\nThe verdict holds after each individual removal. This does not guarantee statistical validity."
                )
            first = next(
                (
                    i
                    for i, t in enumerate(self.trials)
                    if not t.unsupported and t.status != baseline.status
                ),
                0,
            )
            self.grid.setCurrentCell(first, 0)
        self.summary.setText(text)

    def describe(self, index, *_):
        if index < 0 or index >= len(self.trials):
            return
        trial = self.trials[index]
        if trial.unsupported:
            text = i18n.text(
                "This removes the only pair for {0}. The comparison is incomplete."
            ).format(f"{ROLES[trial.entry['role']]}")
        elif trial.changes:
            text = i18n.text("After withdrawal · ") + "   /   ".join(
                f"{AXIS_NAMES[r.axis]} · {self.metrics[r.metric]} · {self.labels[r.status]}"
                for r in trial.changes
            )
        else:
            text = i18n.text(
                "The withdrawal does not change any conclusions by measure. The numerical deviations may vary."
            )
        self.detail.setText(text)
