"""Common-stop measurements behind the multi-flight suggestions."""

from PySide6.QtWidgets import QComboBox, QHeaderView, QPushButton, QVBoxLayout

from pid_tune import i18n

from ..advisor.uncertainty import MIN_UNITS
from ..advisor.variation import variation
from ..analysis.witnesses import source
from .analysis_dialog import AnalysisDialog, Worker
from .before_after import HELP, METRICS, number
from .benchmark import Benchmark
from .maneuvers import table
from .stop_response import fill
from .welcome import paragraph
from .witnesses import AXIS_NAMES

TITLE = i18n.text("Variation across files")


def value(x):
    return "—" if x is None else number(x)


def interval(bounds):
    if bounds is None:
        return "—"
    a, b = bounds
    return i18n.decimal(f"{a:.5g} … {b:.5g}")


class Variation(AnalysisDialog):
    def __init__(self, parent, cache, sessions, active, axes, parameter):
        super().__init__(parent)
        self.setWindowTitle(f"{TITLE} · {parameter}")
        self.resize(990, 760)
        self.active = active
        self.labels = {source(s): f"{s['file']} · {s['index']}" for s in sessions}
        self.worker = Worker(self, variation, cache, sessions, active, axes)
        self.worker.finished.connect(self.finished_analysis)
        layout = QVBoxLayout(self)
        self.mode = QComboBox()
        self.mode.setAccessibleName(i18n.text("Axis"))
        self.mode.addItems([AXIS_NAMES[a] for a in axes])
        self.mode.setEnabled(False)
        layout.addWidget(self.mode)
        self.message = paragraph(i18n.text("Analyzing session evidence…"))
        layout.addWidget(self.message)
        self.summary = table(
            [
                i18n.text("Measurement"),
                i18n.text("Active flight"),
                i18n.text("Median"),
                i18n.text("Observed range"),
                i18n.text("Confidence intervals") + " · 95 %",
            ]
        )
        self.summary.setAccessibleName(TITLE)
        layout.addWidget(self.summary, 1)
        self.benchmark = Benchmark(self)
        layout.addWidget(self.benchmark)
        self.summary.currentCellChanged.connect(self.select_metric)
        layout.addWidget(
            paragraph(
                i18n.text(
                    "Only stops shared by all sessions are compared. The median and range exclude the active file. Each other file counts once. The approximate bootstrap interval requires at least {0} files and distinct bounds. These results do not validate a setting."
                ).format(MIN_UNITS)
            )
        )
        self.sessions = table(
            [
                i18n.text("File · Session"),
                i18n.text("All stops"),
                *(name + unit for name, unit in METRICS),
            ]
        )
        self.sessions.setAccessibleName(i18n.text("Median per flight"))
        for grid in (self.summary, self.sessions):
            grid.horizontalHeader().setSectionResizeMode(
                0, QHeaderView.ResizeMode.ResizeToContents
            )
        for i, help_text in enumerate(HELP, 2):
            self.sessions.horizontalHeaderItem(i).setToolTip(help_text)
        layout.addWidget(self.sessions, 1)
        self.detail = paragraph("")
        layout.addWidget(self.detail)
        self.close_button = QPushButton(i18n.text("Cancel"))
        self.close_button.clicked.connect(self.reject)
        layout.addWidget(self.close_button)
        self.sessions.currentCellChanged.connect(self.explain)
        self.mode.currentIndexChanged.connect(self.draw)

    def draw(self, *_):
        if not self.worker.result:
            return
        review = self.worker.result[self.mode.currentIndex()]
        anchor = review.paired[self.active]
        self.message.setText(
            " · ".join(
                [
                    i18n.text("Active flight"),
                    self.labels[self.active],
                    i18n.text("Other files · {0}").format(review.files),
                    i18n.text("Common stops on this axis · {0}").format(anchor.count)
                    if anchor.count
                    else i18n.text("No common stops"),
                ]
            )
        )
        fill(
            self.summary,
            [
                [
                    name + unit,
                    value(x),
                    value(s.estimate.median),
                    interval(s.extent),
                    interval(s.estimate.bounds),
                ]
                for (name, unit), x, s in zip(
                    METRICS, anchor.metrics, review.spreads, strict=True
                )
            ],
        )
        fill(
            self.sessions,
            [
                [
                    label,
                    str(review.totals[key].count),
                    *map(value, review.paired[key].metrics),
                ]
                for key, label in self.labels.items()
            ],
        )
        if self.summary.currentRow() < 0:
            self.summary.setCurrentCell(2, 0)
        self.select_metric()
        self.sessions.setCurrentCell(0, 0)
        self.explain()

    def select_metric(self, *_):
        index = self.summary.currentRow()
        if index >= 0 and self.worker.result:
            self.benchmark.select(
                self.worker.result[self.mode.currentIndex()], self.active, index
            )

    def explain(self, *_):
        index = self.sessions.currentRow()
        if index < 0:
            return
        review = self.worker.result[self.mode.currentIndex()]
        key = list(self.labels)[index]
        self.detail.setText(
            review.totals[key].reason
            or (
                i18n.text(
                    "No comparable pair. Repeat maneuvers at similar speed, duration and throttle."
                )
                if not review.paired[key].count
                else i18n.text("Maneuvers common to active flight")
            )
        )
