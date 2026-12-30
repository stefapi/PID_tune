"""Guided throttle-event evidence without inferring aerodynamic causality."""

import numpy as np
from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QTabBar, QVBoxLayout

from pid_tune import i18n

from ..analysis.propwash import analyze
from ..blackbox.settings import AXES
from .analysis_dialog import AnalysisDialog, Worker
from .before_after import number
from .context_advice import AdviceBar, throttle_evidence
from .health import card
from .navigation import caption
from .series import COLORS, Curves, Series
from .welcome import paragraph
from .witnesses import AXIS_NAMES

LABELS = {
    "transient": (
        i18n.text("Transitional oscillation"),
        i18n.text(
            "Vibration falls after throttle variation. This passage is compatible with propwash, without establishing the cause. Compare several times before changing the settings."
        ),
    ),
    "persistent": (
        i18n.text("Prolonged oscillation"),
        i18n.text(
            "Vibration remains high. Check if it returns to constant throttle and examine the motor noise before assigning this deviation to propwash."
        ),
    ),
    "pilot": (
        i18n.text("Simultaneous command"),
        i18n.text(
            "The pilot also asks for this axis. Compare a cover with the sticks close to neutral."
        ),
    ),
    "multiple": (
        i18n.text("Closer variations"),
        i18n.text(
            "Several throttle variations overlap. Look for an isolated variation."
        ),
    ),
    "unmatched": (
        i18n.text("Insufficient References"),
        i18n.text(
            "It takes at least eight quiet windows with similar throttle to distinguish this increase from the usual noise."
        ),
    ),
    "short": (
        i18n.text("Next step unavailable"),
        i18n.text(
            "The last window is incomplete or irregular. It is impossible to check if the vibration falls."
        ),
    ),
    "background": (
        i18n.text("High background noise"),
        i18n.text(
            "The increase is not sufficiently distinguished from the noise measured with similar throttle."
        ),
    ),
    "stable": (
        i18n.text("No significant increase"),
        i18n.text(
            "Power after variation does not pass the detection threshold. This does not exclude propwash."
        ),
    ),
}


class ThrottlePlot(Curves):
    def tick_count(self, start, end):
        return 3 if end == 500 else 2

    def background_guides(self, p, left, width, start, end):
        step = width * 250 / (end - start)
        p.fillRect(
            int(left + step), 0, int(step), self.height() - 26, QColor("#1c3049")
        )


class Propwash(AnalysisDialog):
    def __init__(self, parent, cache, session, axis):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Propwash · Variations in throttle"))
        self.resize(1050, 760)
        self.worker = Worker(self, analyze, cache, session)
        self.worker.finished.connect(self.finished_analysis)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)
        layout.addWidget(
            caption(
                i18n.text("DIAGNOSTICS   /   PROPWASH"),
                "step",
            )
        )
        layout.addWidget(
            caption(
                i18n.text("Does the drone oscillate after a throttle variation?"),
                "cardTitle",
            )
        )
        layout.addWidget(
            paragraph(
                i18n.text(
                    "{0} · Session {1} · Power of the gyro between 20 and 90 Hz in (°/s)²"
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
            i18n.text("Searching for throttle variations and control windows...")
        )
        self.message.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:12px; color:#e4edfa"
        )
        layout.addWidget(self.message)
        line = QHBoxLayout()
        self.direction = QComboBox()
        self.direction.addItems(
            [
                i18n.text("All variations"),
                i18n.text("Throttle rises"),
                i18n.text("Throttle drops"),
            ]
        )
        self.direction.setAccessibleName(i18n.text("Throttle direction"))
        self.direction.setEnabled(False)
        line.addWidget(self.direction)
        self.picker = QComboBox()
        self.picker.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.picker.setAccessibleName(i18n.text("Passage to be considered"))
        line.addWidget(self.picker, 1)
        self.count = caption("", "muted")
        line.addWidget(self.count)
        layout.addLayout(line)
        cards = QHBoxLayout()
        self.fields = []
        for title in (
            i18n.text("Before"),
            i18n.text("After"),
            i18n.text("Next"),
            i18n.text("Noise floor at similar throttle"),
        ):
            box = card(cards, title, 1)
            value = caption("—", "title")
            detail = caption("", "muted")
            box.addWidget(value)
            box.addWidget(detail)
            self.fields.append((value, detail))
        layout.addLayout(cards)
        self.legend = QHBoxLayout()
        for name, color in zip(
            (
                i18n.text("● Setpoint"),
                i18n.text("● Gyro"),
                i18n.text("● Throttle"),
            ),
            COLORS,
            strict=True,
        ):
            legend = caption(name, "entryTitle")
            legend.setStyleSheet(f"color:{color}")
            self.legend.addWidget(legend)
        self.legend.addStretch()
        self.level = caption("", "muted")
        self.legend.addWidget(self.level)
        layout.addLayout(self.legend)
        self.plot = ThrottlePlot()
        self.plot.setAccessibleName(
            i18n.text("Setpoint, gyro and throttle around variation")
        )
        layout.addWidget(self.plot, 1)
        self.note = paragraph("")
        layout.addWidget(self.note)
        self.close_button = QPushButton(i18n.text("Cancel"))
        self.close_button.clicked.connect(self.reject)
        self.advice = AdviceBar(self, getattr(parent, "host", parent), session)
        layout.addLayout(self.advice)
        self.mode.currentChanged.connect(self.draw)
        self.direction.currentIndexChanged.connect(self.draw)
        self.picker.currentIndexChanged.connect(self.trace)

    def draw(self):
        self.direction.setEnabled(True)
        axis = AXES[self.mode.currentIndex()]
        sign = (0, 1, -1)[self.direction.currentIndex()]
        self.rows = [r for r in self.worker.result[axis] if sign * r.change >= 0]
        hits = sum(r.status == "transient" for r in self.rows)
        self.count.setText(
            i18n.text("Transits · {0} / {1}").format(f"{hits}", f"{len(self.rows)}")
        )
        selected = self.picker.currentData()
        with QSignalBlocker(self.picker):
            self.picker.clear()
            for row in self.rows:
                delta = ("+" if row.change > 0 else "") + number(row.change)
                self.picker.addItem(
                    (
                        i18n.text("{0} s   ·   {1} pts of throttle ·   {2}").format(
                            f"{number(row.seconds)}",
                            f"{delta}",
                            f"{LABELS[row.status][0]}",
                        )
                    ),
                    row.seconds,
                )
            index = next(
                (i for i, r in enumerate(self.rows) if r.seconds == selected), 0
            )
            self.picker.setCurrentIndex(index)
        self.picker.setEnabled(bool(self.rows))
        self.trace(self.picker.currentIndex())

    def trace(self, index):
        if index < 0:
            self.advice.update_evidence(None)
            self.message.setText(
                i18n.text(
                    "No usable variation for this axis and direction. Check the data, exclusions and duration of passages."
                )
            )
            self.plot.display([], (), "", i18n.text("No curve available"))
            self.note.clear()
            self.level.clear()
            for value, detail in self.fields:
                value.setText("—")
                detail.clear()
            return
        r = self.rows[index]
        self.message.setText(LABELS[r.status][1])
        self.advice.update_evidence(
            throttle_evidence(AXES[self.mode.currentIndex()], r, LABELS[r.status][0])
        )
        for (field, detail), n, text in zip(
            self.fields,
            (*r.gyro, r.late, r.background),
            (
                i18n.text("-250 to 0 ms"),
                i18n.text("0 to 250 ms"),
                i18n.text("250 to 500 ms"),
                (i18n.text("{0} tell-tale windows").format(f"{r.controls}")),
            ),
            strict=True,
        ):
            field.setText(number(n) if n is not None else "—")
            detail.setText(text)
        self.level.setText(
            i18n.text("Mean throttle after · {0} %").format(f"{number(r.gas)}")
        )
        blank = np.full_like(r.time_ms, np.nan)
        self.plot.display(
            [
                Series(r.time_ms, (r.requested, blank)),
                Series(r.time_ms, (r.measured, blank), COLORS[1]),
                Series(r.time_ms, (blank, r.throttle), COLORS[2]),
            ],
            (i18n.text("Axis °/s"), i18n.text("Throttle %")),
            "ms",
            "",
            bounds=(-250, 500 if r.late is not None else 250),
        )
        self.note.setText(
            i18n.text(
                "At 0 ms, the throttle varied by at least 20 points in 200 ms. Setpoint power before and after · {0} → {1} (°/s)². The baseline is the 75th percentile of the quiet windows at ±10 points of throttle."
            ).format(f"{number(r.command[0])}", f"{number(r.command[1])}")
        )
