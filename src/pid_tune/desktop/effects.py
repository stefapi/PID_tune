"""Practical significance in the calibration summary."""

import sqlite3

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QGridLayout,
    QHeaderView,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..advisor.effects import evaluate, protocol, save_minimums
from ..advisor.gains import GUARDS
from ..advisor.uncertainty import MIN_UNITS
from .maneuvers import table
from .navigation import caption
from .stop_response import fill
from .welcome import paragraph
from .witnesses import AXIS_NAMES

LABELS = {
    "missing": i18n.text("Insufficient data"),
    "adverse": i18n.text("Degradation"),
    "uncertain": i18n.text("Uncertain"),
    "within": i18n.text("Within A/A variation"),
    "small": i18n.text("Below useful gain"),
    "above": i18n.text("Above A/A variation"),
    "useful": i18n.text("Useful gain"),
}


def number(value):
    return "—" if value is None else i18n.decimal(f"{value:.5g}")


class Effects(QWidget):
    def __init__(self, assistant, metrics):
        super().__init__()
        self.book = assistant.book
        self.cache = assistant.cache
        self.metrics = metrics
        layout = QVBoxLayout(self)
        self.message = paragraph("")
        layout.addWidget(self.message)
        controls = QGridLayout()
        layout.addLayout(controls)
        self.inputs = {}
        for i, key in enumerate(GUARDS):
            title = metrics[key] + (" (D²)" if key == "d_power" else "")
            box = QDoubleSpinBox()
            box.setAccessibleName(title)
            box.setDecimals(4)
            box.setRange(0, 100 if key == "margin_percent" else 1e9)
            box.setSpecialValueText("—")
            box.setSingleStep(0.1)
            box.valueChanged.connect(self.changed)
            self.inputs[key] = box
            controls.addWidget(caption(title, "muted"), 0, i)
            controls.addWidget(box, 1, i)
        self.save = QPushButton(i18n.text("Save"))
        self.save.clicked.connect(self.store)
        controls.addWidget(self.save, 1, len(GUARDS))
        self.grid = table(
            [
                i18n.text("Axis"),
                i18n.text("Measurement"),
                "A/A",
                i18n.text("Effective threshold"),
                i18n.text("Calibration B − A"),
                i18n.text("Validation B - A"),
                i18n.text("Adjusted p"),
                i18n.text("Decision"),
            ]
        )
        self.grid.setAccessibleName(i18n.text("Useful gain"))
        self.grid.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.grid.verticalHeader().setDefaultSectionSize(36)
        layout.addWidget(self.grid, 1)
        layout.addWidget(
            paragraph(
                i18n.text(
                    "The threshold is the higher of your minimum and the upper A/A limit. Both A/B intervals must clear it in the favorable direction, with adjusted p ≤ 0.05 in validation. A/B columns show medians. This does not change the verdict."
                )
            )
        )
        self.requirement = paragraph(
            i18n.text(
                "Each phase needs at least {0} independent pairs and distinct interval bounds."
            ).format(MIN_UNITS)
        )
        layout.addWidget(self.requirement)
        self.saved = None
        self.save.setEnabled(False)
        try:
            self.saved = protocol(self.cache, self.book)
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.message.setText(str(exc))
        for i, box in enumerate(self.inputs.values()):
            box.setEnabled(bool(self.saved and not self.saved.locked))
            if self.saved:
                box.setValue(self.saved.minimums[i])
        if self.saved:
            self.changed()

    def values(self):
        return tuple(box.value() for box in self.inputs.values())

    def changed(self):
        if not self.saved:
            return
        dirty = self.values() != self.saved.minimums
        self.save.setEnabled(dirty and not self.saved.locked)
        if self.saved.locked:
            text = i18n.text(
                "Minimum gains locked at first validation. A dash means no minimum was set."
            )
        elif dirty:
            text = i18n.text(
                "Save your changes to apply them. The table still uses the saved values."
            )
        else:
            text = i18n.text(
                "Set minimum gains before the first validation. Leave a dash to compare with A/A only."
            )
        self.message.setText(text)

    def store(self):
        try:
            self.saved = save_minimums(self.cache, self.book, self.saved, self.values())
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.message.setText(str(exc))
            return
        self.changed()
        self.draw(self.rows, self.estimates)

    def draw(self, rows, estimates):
        self.rows, self.estimates = rows, estimates
        if not self.saved:
            return
        comparisons = self.saved.comparisons(self.book)
        statuses = []
        data = []
        for row in rows:
            key = row.axis, row.metric
            minimum = self.saved.minimums[GUARDS.index(row.metric)]
            effect = evaluate(row, estimates, minimum, comparisons)
            statuses.append(effect.status)
            data.append(
                [
                    AXIS_NAMES[row.axis],
                    self.metrics[row.metric],
                    number(effect.noise),
                    number(effect.limit),
                    number(estimates["calibration"][key].median),
                    number(estimates["validation"][key].median),
                    number(effect.adjusted_p),
                    LABELS[effect.status],
                ]
            )
        self.requirement.setVisible("missing" in statuses)
        fill(self.grid, data)
        for i, row in enumerate(rows):
            if row.primary:
                self.grid.item(i, 1).setForeground(QColor("#70acff"))
            if statuses[i] == "adverse":
                self.grid.item(i, 7).setForeground(QColor("#ffc067"))
        self.grid.scrollToTop()
