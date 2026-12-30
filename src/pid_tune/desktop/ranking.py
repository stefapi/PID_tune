"""Objective selection shared by flight trends and personal calibration."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..advisor import ranking
from ..advisor.gains import GUARDS
from .before_after import METRICS
from .configuration import ConfigurationDialog
from .effects import LABELS, number
from .maneuvers import table
from .ranges import STATUS
from .stop_response import fill
from .welcome import paragraph

TITLE = i18n.text("Ranking by goal")
GOALS = {
    "balanced": i18n.text("Balanced"),
    "freestyle": i18n.text("Freestyle"),
    "racing": i18n.text("Racing"),
    "cinematic": i18n.text("Cinematic"),
    "long_range": i18n.text("Long range"),
}
REASONS = {
    **STATUS,
    "missing": i18n.text("Insufficient data"),
    "stops": i18n.text("No common stops"),
    "anchor": i18n.text("Comparison unavailable"),
    "single": i18n.text("Only one comparable configuration"),
    "saturation": i18n.text("Low confidence") + " · " + i18n.text("Motor limit"),
    "low": i18n.text("Low confidence"),
    "observed": i18n.text("Measured"),
}


def positions(scores):
    """Share ranks on ties at display precision."""
    previous = None
    rank = "—"
    for index, score in enumerate(scores, 1):
        if score is not None and score != previous:
            rank = str(index)
        yield "—" if score is None else rank
        previous = score


class Ranking(QWidget):
    def __init__(self, columns):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.goal = QComboBox()
        self.goal.setAccessibleName(TITLE)
        for key, title in GOALS.items():
            self.goal.addItem(title, key)
        self.controls = QHBoxLayout()
        self.controls.addWidget(self.goal, 1)
        layout.addLayout(self.controls)
        self.grid = table([""] * columns)
        self.grid.setAccessibleName(TITLE)
        self.grid.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.grid.verticalHeader().setDefaultSectionSize(54)
        layout.addWidget(self.grid, 1)
        self.note = paragraph("")
        layout.addWidget(self.note)
        self.goal.currentIndexChanged.connect(self.draw)

    def set_rows(self, headings, data, explanation):
        self.grid.setHorizontalHeaderLabels(headings)
        fill(self.grid, data)
        self.grid.scrollToTop()
        if self.goal.currentData() == "long_range":
            explanation += " " + i18n.text(
                "Noise and motor headroom do not measure battery life."
            )
        self.note.setText(explanation)


class FlightRanking(Ranking):
    def __init__(self, history, labels):
        super().__init__(10)
        self.active = history.active.key
        self.flights = [f for f in history.flights if f.key in history.live]
        self.labels = dict(labels)
        self.paired = None
        self.compare = QPushButton(i18n.text("Compare settings"))
        self.controls.addWidget(self.compare)
        self.compare.clicked.connect(self.inspect)
        self.grid.currentCellChanged.connect(self.update_selection)
        self.keys = []

    def update_selection(self):
        row = self.grid.currentRow()
        self.compare.setEnabled(
            0 <= row < len(self.keys) and self.keys[row] != self.active
        )

    def inspect(self):
        selected = self.keys[self.grid.currentRow()]
        lookup = {f.key: f for f in self.flights}
        dialog = ConfigurationDialog(
            self, [lookup[self.active], lookup[selected]], lookup[self.active]
        )
        dialog.exec()
        dialog.deleteLater()

    def draw(self):
        if not self.paired:
            return
        goal = self.goal.currentData()
        results = ranking.rank(self.flights, self.active, self.paired, goal)
        titles = [label for label, _ in METRICS] + [i18n.text("Motor Margin")]
        weights = ranking.WEIGHTS[goal]
        headings = [
            i18n.text("Rank"),
            i18n.text("Flight · Session"),
            i18n.text("Setting"),
            i18n.text("Score"),
            i18n.text("Evidence"),
            *(
                f"{label}\n{weight} %"
                for label, weight in zip(titles, weights, strict=True)
            ),
        ]
        rows = []
        details = []
        self.keys = []
        for pos, group in zip(
            positions(r.score for r in results), results, strict=True
        ):
            key = self.active if self.active in group.keys else group.keys[0]
            self.keys.append(key)
            _, name, value = self.labels[key]
            if key == self.active:
                name += i18n.text(" · active")
            details.append("\n".join(self.labels[k][1] for k in group.keys))
            score = number(group.score)
            if group.bounds:
                a, b = group.bounds
                score += f"\n[{number(a)} … {number(b)}]"
            data = [
                number(x) + unit
                for x, unit in zip(group.metrics, (" %", " ms", " °/s", "", " %"))
            ]
            rows.append(
                [
                    pos,
                    f"{name}\nn = {len(group.keys)}",
                    value,
                    score,
                    REASONS[group.status],
                    *(data or ["—"] * 5),
                ]
            )
        self.set_rows(
            headings,
            rows,
            i18n.text(
                "Higher scores favor this goal relative to the active flight. Weights appear under each metric. Identical settings are grouped. Brackets show a 95% bootstrap interval when available. Exploratory only."
            ),
        )
        for i, group in enumerate(results):
            self.grid.item(i, 1).setToolTip(details[i])
            if group.status in ("low", "saturation"):
                self.grid.item(i, 4).setForeground(QColor("#ffc067"))
            if self.active in group.keys:
                self.grid.setCurrentCell(i, 0)
        self.update_selection()


class CalibrationRanking(Ranking):
    def __init__(self, balance):
        super().__init__(8)
        self.balance = balance
        self.items = None
        self.grid.cellDoubleClicked.connect(self.inspect)

    def inspect(self, row, column):
        self.balance.choice.setCurrentIndex(
            self.balance.choice.findData(self.values[row])
        )
        self.balance.tabs.setCurrentWidget(self.balance.effects)

    def draw(self):
        saved = self.balance.effects.saved
        if not saved:
            self.note.setText(self.balance.effects.message.text())
            return
        if self.items is None:
            self.items = ranking.candidates(self.balance.book, saved)
        goal = self.goal.currentData()
        weights = ranking.calibration_weights(goal)
        headings = [
            i18n.text("Rank"),
            i18n.text("Observed value B"),
            i18n.text("Score"),
            i18n.text("Decision"),
            *(f"{self.balance.effects.metrics[k]}\n{weights[k]} %" for k in GUARDS),
        ]
        ordered = ranking.ranked_candidates(self.items, goal)
        self.values = [item.value for _, item in ordered]
        rows = [
            [
                pos,
                str(item.value),
                number(score),
                LABELS[item.status],
                *(LABELS[item.criteria[k]] for k in GUARDS),
            ]
            for pos, (score, item) in zip(
                positions(score for score, _ in ordered), ordered, strict=True
            )
        ]
        self.set_rows(
            headings,
            rows,
            i18n.text(
                "Points count useful gains reproduced on every required axis. Incomplete, uncertain or adverse results prevent ranking. Double-click a value to inspect the evidence."
            )
            if rows
            else i18n.text("Insufficient data"),
        )
