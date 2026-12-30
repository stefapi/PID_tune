"""Guided comparison of positive and negative stops within a single session."""

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QTabBar, QVBoxLayout

from pid_tune import i18n

from ..analysis.asymmetry import analyze
from ..analysis.before_after import GRID
from ..blackbox.settings import AXES
from .analysis_dialog import AnalysisDialog, Worker
from .before_after import HELP, METRICS, number
from .context_advice import AdviceBar, direction_evidence
from .health import card
from .navigation import caption
from .series import COLORS, Series
from .stop_plot import StopPlot
from .welcome import paragraph
from .witnesses import AXIS_NAMES


class Asymmetry(AnalysisDialog):
    def __init__(self, parent, cache, session, axis):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Asymmetries · Free Acro Stops"))
        self.resize(1040, 755)
        self.worker = Worker(self, analyze, cache, session)
        self.worker.finished.connect(self.finished_analysis)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        layout.addWidget(
            caption(
                i18n.text("DIAGNOSTICS / ASYMMETRIES"),
                "step",
            )
        )
        layout.addWidget(
            caption(
                i18n.text("Does the drone stop the same way in both directions?"),
                "cardTitle",
            )
        )
        layout.addWidget(
            paragraph(
                i18n.text(
                    "{0} · Session {1} · The signs follow the Betaflight setpoint."
                ).format(f"{session['file']}", f"{session['index']}")
            )
        )
        self.mode = QTabBar()
        for key in AXES:
            self.mode.addTab(AXIS_NAMES[key])
        self.mode.setCurrentIndex(AXES.index(axis) if axis in AXES else 0)
        self.mode.setEnabled(False)
        layout.addWidget(self.mode)
        self.message = paragraph(
            i18n.text(
                "Searching for opposing maneuvers at speed, duration and similar throttle..."
            )
        )
        self.message.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:12px; color:#e4edfa"
        )
        layout.addWidget(self.message)
        metrics = QHBoxLayout()
        self.fields = []
        for i, (label, _) in enumerate(METRICS):
            box = card(metrics, label, 1)
            box.itemAt(0).widget().setToolTip(HELP[i])
            sides = QHBoxLayout()
            fields = []
            for sign, color in zip(
                (i18n.text("Positive"), i18n.text("Negative")),
                COLORS[:2],
                strict=True,
            ):
                column = QVBoxLayout()
                column.addWidget(caption(sign, "muted"))
                field = caption("—", "entryTitle")
                field.setAccessibleName(sign)
                field.setStyleSheet(f"color:{color}")
                fields.append(field)
                column.addWidget(field)
                sides.addLayout(column, 1)
            box.addLayout(sides)
            delta = caption(i18n.text("Median difference · —"), "muted")
            box.addWidget(delta)
            self.fields.append((*fields, delta))
        layout.addLayout(metrics)
        line = QHBoxLayout()
        self.pair = QComboBox()
        self.pair.setAccessibleName(i18n.text("Median or pair of opposing maneuvers"))
        line.addWidget(self.pair, 1)
        for text, color in zip(
            (
                i18n.text("● Positive direction"),
                i18n.text("● Negative direction"),
            ),
            COLORS[:2],
            strict=True,
        ):
            legend = caption(text, "entryTitle")
            legend.setStyleSheet(f"color:{color}")
            line.addWidget(legend)
        self.plot = StopPlot()
        line.addWidget(self.plot.zoom)
        layout.addLayout(line)
        layout.addWidget(self.plot, 1)
        layout.addWidget(
            paragraph(
                i18n.text(
                    "The curves are oriented in the direction of the maneuver. Below zero, the drone goes in the opposite direction. The maps summarize all the pairs. The median difference is calculated pair by pair, positive direction less negative direction."
                )
            )
        )
        self.close_button = QPushButton(i18n.text("Cancel"))
        self.close_button.clicked.connect(self.reject)
        self.advice = AdviceBar(self, getattr(parent, "host", parent), session)
        layout.addLayout(self.advice)
        self.mode.currentChanged.connect(self.draw)
        self.pair.currentIndexChanged.connect(self.trace)
        self.pair.setEnabled(False)
        self.plot.display([], (), "", i18n.text("Analyzing"))

    def finished_analysis(self):
        if not self.worker.result:
            self.plot.display([], (), "", i18n.text("No curve available"))
        super().finished_analysis()

    def draw(self):
        axis = AXES[self.mode.currentIndex()]
        data = self.worker.result[axis]
        self.result = data.result
        self.advice.update_evidence(direction_evidence(axis, data))
        count = self.result.count if self.result else 0
        text = (
            i18n.text("Usable stops · {0} positive and {1} negative ·   ").format(
                f"{data.positive}", f"{data.negative}"
            )
        ) + (
            i18n.text("1 matched pair")
            if count == 1
            else (i18n.text("{0} pairs retained").format(f"{count}"))
        )
        if not count:
            text += ". " + data.reason
        elif count < 5:
            text += i18n.text(
                ". Few comparable maneuvers. Repeat the maneuvers before concluding."
            )
        else:
            text += i18n.text(
                ". A deviation is not sufficient to identify a mechanical cause or adjustment."
            )
        self.message.setText(text)
        differences = data.differences()
        for i, (plus, minus, delta) in enumerate(self.fields):
            a, b = self.result.metrics[i] if count else (None, None)
            unit = METRICS[i][1]
            plus.setText(number(a) + unit if a is not None else "—")
            minus.setText(number(b) + unit if b is not None else "—")
            diff = differences[i]
            suffix = " pts" if i == 0 else unit
            delta.setText(
                i18n.text("Median gap · ")
                + (
                    ("+" if diff > 0 else "") + number(diff) + suffix
                    if diff is not None
                    else "—"
                )
            )
        with QSignalBlocker(self.pair):
            self.pair.clear()
            self.pair.addItem(
                i18n.text("Median curves") if count else i18n.text("No pair")
            )
            if count:
                for i, (a, b) in enumerate(self.result.pairs, 1):
                    self.pair.addItem(
                        i18n.text("Pair {0}   · + at {1} s / − at {2} s").format(
                            f"{i}", f"{number(a.relative_s)}", f"{number(b.relative_s)}"
                        )
                    )
        self.pair.setEnabled(bool(count))
        self.trace(0)

    def trace(self, index):
        if not self.result or index < 0:
            self.plot.display(
                [],
                (),
                "",
                i18n.text("No stop paired on this axis"),
            )
            return
        curves = (
            self.result.curves
            if index == 0
            else [s.curve for s in self.result.pairs[index - 1]]
        )
        self.plot.stops(
            [
                Series(GRID, (curve,), color)
                for curve, color in zip(curves, COLORS[:2], strict=True)
            ],
            (i18n.text("Positive"), i18n.text("Negative")),
        )
