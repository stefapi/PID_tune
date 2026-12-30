"""Objective selection shared by flight trends and personal calibration."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..advisor import ranking
from ..advisor.gains import GUARDS
from ..advisor.uncertainty import MIN_UNITS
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


class ScoreDialog(QDialog):
    """Explain a single file, keeping its configuration's median separate."""

    def __init__(self, parent, group):
        super().__init__(parent)
        self.setWindowTitle(
            " · ".join(filter(None, (i18n.text("Score breakdown"), parent.axis)))
        )
        self.resize(990, 530)
        self.panel = parent
        self.group = group
        layout = QVBoxLayout(self)
        self.goal = parent.goal.currentData()
        base = parent.paired[parent.active]
        layout.addWidget(
            paragraph(
                " · ".join(
                    [
                        GOALS[self.goal],
                        i18n.text("Active flight"),
                        parent.labels[parent.active][1],
                        i18n.text("Common stops on this axis · {0}").format(base.count),
                    ]
                )
            )
        )
        self.file = QComboBox()
        self.file.setAccessibleName(i18n.text("Flight · Session"))
        for key in group.keys:
            self.file.addItem(parent.labels[key][1], key)
        if parent.active in group.keys:
            self.file.setCurrentIndex(group.keys.index(parent.active))
        layout.addWidget(self.file)
        self.scores = paragraph("")
        layout.addWidget(self.scores)
        self.grid = table(
            [
                i18n.text("Measurement"),
                i18n.text("Active flight"),
                i18n.text("Flight"),
                "Δ",
                i18n.text("Contribution"),
                i18n.text("Gap benchmark"),
            ]
        )
        self.grid.setAccessibleName(i18n.text("Score breakdown"))
        self.grid.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.grid.verticalHeader().setDefaultSectionSize(40)
        layout.addWidget(self.grid, 1)
        layout.addWidget(
            paragraph(
                i18n.text(
                    "Δ is the selected flight minus the active flight. Positive points favor the selected flight. The file score sums the contributions before rounding. The configuration score is the median of its file scores."
                )
            )
        )
        self.note = paragraph("")
        layout.addWidget(self.note)
        close = QPushButton(i18n.text("Close"))
        close.clicked.connect(self.reject)
        layout.addWidget(close)
        self.file.currentIndexChanged.connect(self.draw)
        self.draw()

    def draw(self, *_):
        panel = self.panel
        key = self.group.keys[self.file.currentIndex()]
        detail = ranking.explain(
            panel.results, panel.active, panel.paired, self.goal, key
        )
        base = panel.paired[panel.active]
        self.scores.setText(
            "   |   ".join(
                [
                    i18n.text("File score") + " " + number(detail.score),
                    i18n.text("Median")
                    + " "
                    + number(self.group.score)
                    + f" (n = {len(self.group.keys)})",
                    REASONS[self.group.status],
                ]
            )
        )
        labels = [*METRICS, (i18n.text("Motor Margin"), " %")]
        rows = []
        for (name, unit), weight, ref, x, points, limit in zip(
            labels,
            ranking.WEIGHTS[self.goal],
            (*base.metrics, base.margin),
            detail.values,
            detail.points,
            detail.limits,
            strict=True,
        ):
            gap = x - ref
            threshold = "—"
            if limit is not None:
                threshold = f"|Δ| {'>' if abs(gap) > limit else '≤'} {number(limit)}"
            rows.append(
                [
                    f"{name}{unit} · {weight} %",
                    number(ref),
                    number(x),
                    i18n.decimal(f"{gap:+.5g}"),
                    i18n.decimal(f"{points:+.5g}"),
                    threshold,
                ]
            )
        fill(self.grid, rows)
        for i, points in enumerate(detail.points):
            if points:
                self.grid.item(i, 4).setForeground(
                    QColor("#71dcbe" if points > 0 else "#ffc067")
                )
        if panel.active in self.group.keys:
            text = i18n.text("Identical recorded settings")
        elif all(limit is None for limit in detail.limits):
            text = i18n.text(
                "No benchmark without at least {0} other files and distinct interval bounds."
            ).format(MIN_UNITS)
        else:
            text = i18n.text(
                "The benchmark uses the upper confidence bound for median absolute gaps at unchanged settings. Exceeding it does not prove a tuning effect."
            )
        self.note.setText(
            i18n.text("Other files at unchanged settings · {0}").format(detail.repeats)
            + " · "
            + text
        )


class FlightRanking(Ranking):
    def __init__(self, history, labels, axis=""):
        super().__init__(10)
        self.axis = axis
        self.active = history.active.key
        self.flights = [f for f in history.flights if f.key in history.live]
        self.labels = dict(labels)
        self.paired = None
        self.results = []
        self.breakdown = QPushButton(i18n.text("Score breakdown"))
        self.breakdown.setEnabled(False)
        self.breakdown.clicked.connect(self.explain)
        self.controls.addWidget(self.breakdown)
        self.compare = QPushButton(i18n.text("Compare settings"))
        self.controls.addWidget(self.compare)
        self.compare.clicked.connect(self.inspect)
        self.grid.currentCellChanged.connect(self.update_selection)
        self.keys = []

    def update_selection(self):
        row = self.grid.currentRow()
        self.breakdown.setEnabled(
            0 <= row < len(self.results) and self.results[row].score is not None
        )
        self.compare.setEnabled(
            0 <= row < len(self.keys) and self.keys[row] != self.active
        )

    def explain(self):
        if self.breakdown.isEnabled():
            dialog = ScoreDialog(self, self.results[self.grid.currentRow()])
            dialog.exec()
            dialog.deleteLater()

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
        self.results = results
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
