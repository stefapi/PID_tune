"""Read-only bootstrap estimates for the selected calibration value."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHeaderView, QVBoxLayout, QWidget

from pid_tune import i18n

from ..advisor.personal import ROLES
from ..advisor.uncertainty import MIN_UNITS, Estimate, pair_intervals
from .maneuvers import table
from .stop_response import fill
from .welcome import paragraph
from .witnesses import AXIS_NAMES


def display(estimate: Estimate) -> str:
    if estimate.median is None:
        return "—"
    center = i18n.decimal(f"{estimate.median:+.4g}")
    if estimate.bounds is None:
        return center + "\n—"
    a, b = estimate.bounds
    return center + "\n" + i18n.decimal(f"[{a:+.4g} … {b:+.4g}]")


class Uncertainty(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        self.grid = table(
            [
                i18n.text("Axis"),
                i18n.text("Measurement"),
                "A/A |Δ|",
                i18n.text("Calibration B − A"),
                i18n.text("Validation B - A"),
            ]
        )
        self.grid.setAccessibleName(i18n.text("Confidence intervals"))
        self.grid.verticalHeader().setDefaultSectionSize(54)
        self.grid.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        layout.addWidget(self.grid, 1)
        layout.addWidget(
            paragraph(
                i18n.text(
                    "Median and approximate 95% bootstrap interval per measurement. Each independent pair counts once. A/A uses absolute differences. A/B uses signed differences. No interval below {0} pairs or when both limits coincide. These estimates do not change the verdict."
                ).format(MIN_UNITS)
            )
        )

    def draw(self, book, value, rows, metrics):
        estimates = pair_intervals(book, value)
        for col, role in enumerate(ROLES, 2):
            header = self.grid.horizontalHeaderItem(col)
            count = next(iter(estimates[role].values())).count
            header.setText(f"{header.text().splitlines()[0]}\nn = {count}")
        fill(
            self.grid,
            [
                [
                    AXIS_NAMES[r.axis],
                    metrics[r.metric] + (" (D²)" if r.metric == "d_power" else ""),
                    *(display(estimates[role][r.axis, r.metric]) for role in ROLES),
                ]
                for r in rows
            ],
        )
        for row in range(len(rows)):
            for col in range(2, 5):
                self.grid.item(row, col).setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.grid.scrollToTop()
