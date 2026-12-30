"""Session-local planning aid. No calibration or Advisor writes."""

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QVBoxLayout, QWidget

from pid_tune import i18n

from ..advisor.uncertainty import MIN_UNITS
from .before_after import METRICS
from .welcome import paragraph


def amount(x):
    return i18n.decimal(f"{x:.5g}")


class Benchmark(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.minimums = {}
        self.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.label = paragraph("")
        controls.addWidget(self.label, 1)
        self.minimum = QDoubleSpinBox()
        self.minimum.setRange(0, 1e9)
        self.minimum.setDecimals(4)
        self.minimum.setSingleStep(0.1)
        self.minimum.setSpecialValueText("—")
        self.minimum.valueChanged.connect(self.update_limit)
        controls.addWidget(self.minimum)
        self.result = paragraph("")
        layout.addWidget(self.result)
        self.help = paragraph(
            i18n.text(
                "The benchmark is the larger of your minimum and the upper confidence bound for the median absolute gap from the active flight. It does not change your calibration."
            )
        )
        layout.addWidget(self.help)

    def select(self, review, active, column):
        self.key = (review.axis, column)
        self.spread = review.spreads[column]
        self.baseline = review.paired[active].metrics[column]
        name, unit = METRICS[column]
        if column == 0:
            unit = " " + i18n.text("percentage points")
        title = name + " · " + unit.strip() if unit else name
        available = self.spread.deviation.bounds is not None
        if available:
            title = i18n.text("Minimum desired decrease") + " · " + title
        self.label.setText(title)
        self.minimum.setAccessibleName(title)
        with QSignalBlocker(self.minimum):
            self.minimum.setValue(self.minimums.get(self.key, 0))
        self.minimum.setVisible(available)
        self.update_limit(self.minimum.value())
        self.show()

    def update_limit(self, minimum):
        self.minimums[self.key] = minimum
        gap = self.spread.deviation
        self.help.setVisible(gap.bounds is not None)
        if gap.median is None:
            self.result.setText(i18n.text("Insufficient data"))
            return
        parts = [i18n.text("Median absolute gap") + " · " + amount(gap.median)]
        limit = self.spread.threshold(minimum)
        if limit is None:
            parts.append(
                i18n.text(
                    "No benchmark without at least {0} other files and distinct interval bounds."
                ).format(MIN_UNITS)
            )
        else:
            lo, hi = gap.bounds
            parts.append(f"95 % · [{amount(lo)} … {amount(hi)}]")
            parts.append(i18n.text("Decrease to exceed") + " · " + amount(limit))
            if limit >= self.baseline:
                parts.append(
                    i18n.text(
                        "This decrease cannot be exceeded from the current value."
                    )
                )
        self.result.setText("   |   ".join(parts))
