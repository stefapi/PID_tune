"""Read-only comparison of pilot inputs preceding two stops."""

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QPushButton, QVBoxLayout

from pid_tune import i18n

from ..analysis.release import release
from ..analysis.witness_inputs import GRID_US
from ..analysis.witnesses import LIMITS, compare
from .health import card
from .navigation import caption
from .series import Curves, Series
from .welcome import paragraph
from .witnesses import AXIS_NAMES, REASONS, REGIMES

COLORS = ("#ffba62", "#5de0cb")


def fmt(value, digits=1):
    return "—" if value is None else (i18n.decimal(f"{value:.{digits}f}"))


def profile(detail):
    stop = detail.stop
    if not stop or not stop.inputs.series:
        return None
    primary, _, _, throttle = stop.inputs.series
    return Series(
        GRID_US / 1000,
        (np.asarray(primary) * stop.identity.direction, np.asarray(throttle)),
        COLORS[detail.side],
        dashed=bool(detail.side),
    )


class CommandPlot(Curves):
    def tick_count(self, start, end):
        return 5

    def background_guides(self, p, left, width, start, end):
        lo, hi = self.scale_lines[0].rows[0]
        if hi <= lo:
            return
        height = (self.height() - 28) / 2
        for time, level, color in self.markers:
            x = left + width * (time - start) / (end - start)
            y = 7 + (hi - level) * (height - 14) / (hi - lo)
            p.setPen(QPen(QColor(color), 1, Qt.PenStyle.DotLine))
            p.drawLine(QPointF(x, y), QPointF(x, height))
            p.setPen(QPen(QColor(color), 2))
            p.setBrush(QColor("#121d30"))
            p.drawEllipse(QPointF(x, y), 5, 5)

    def show_profiles(self, lines, markers):
        self.markers = markers
        self.scale_lines = []
        if lines:
            primary = np.concatenate([line.rows[0] for line in lines])
            self.scale_lines = [
                Series(
                    np.array([-150, 0]),
                    (
                        np.array([min(0, primary.min()), max(0, primary.max())]),
                        np.array([0, 100]),
                    ),
                )
            ]
        self.display(
            lines,
            (i18n.text("Setpoint °/s"), i18n.text("Throttle %")),
            "ms",
            i18n.text("Incomplete setpoints"),
        )


class GestureOverlay(QDialog):
    def __init__(self, parent, row, selected):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Compare maneuvers"))
        self.resize(1010, 680)
        self.selected = selected
        self.others = [d for d in row.details if d.side != selected.side]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(14)
        layout.addWidget(
            caption(
                i18n.text("PERSONAL CALIBRATION   /   COMPARE MANEUVERS"),
                "step",
            )
        )
        top = QHBoxLayout()
        top.addWidget(
            caption(
                (
                    i18n.text("{0} · Flight {1} at {2} s").format(
                        f"{AXIS_NAMES[row.axis]}",
                        f"{selected.side + 1}",
                        f"{fmt(selected.seconds, 3)}",
                    )
                ),
                "cardTitle",
            )
        )
        top.addStretch()
        top.addWidget(
            caption(
                (
                    i18n.text("Compare with the flight {0}").format(
                        f"{2 - selected.side}"
                    )
                ),
                "muted",
            )
        )
        self.choice = QComboBox()
        self.choice.setAccessibleName(i18n.text("Stop from the other flight"))
        self.choice.addItem(
            i18n.text("Choose a stop")
            if self.others
            else i18n.text("No stop on this axis")
        )
        for i, d in enumerate(self.others, 1):
            label = f"{fmt(d.seconds, 3)} s · {fmt(d.peak)} °/s"
            if d.seconds == selected.partner:
                label += i18n.text(" · Pair selected")
                self.choice.addItem(label)
                self.choice.setCurrentIndex(i)
            else:
                self.choice.addItem(label)
        self.choice.setEnabled(bool(self.others))
        top.addWidget(self.choice)
        layout.addLayout(top)
        self.status = paragraph("")
        self.status.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:12px; color:#e4edfa"
        )
        layout.addWidget(self.status)
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        graph = card(body, i18n.text("Inputs before the stop"), 3)
        legend = QHBoxLayout()
        self.labels = []
        for color in COLORS:
            label = caption("", "muted")
            label.setStyleSheet(f"color:{color}")
            legend.addWidget(label)
            self.labels.append(label)
        graph.addLayout(legend)
        self.plot = CommandPlot()
        self.plot.setAccessibleName(
            i18n.text("Signed setpoint and throttle last 150 milliseconds")
        )
        graph.addWidget(self.plot, 1)
        graph.addWidget(
            paragraph(
                i18n.text(
                    "The circles mark 50% of the peak. The zero time corresponds to the entry of the set into neutral zone."
                )
            )
        )
        self.timing = paragraph("")
        self.timing.setStyleSheet(
            "background:#0d1521; border-radius:8px; padding:10px; color:#e4edfa"
        )
        graph.addWidget(self.timing)
        right = card(body, i18n.text("Differences in maneuvers"), 2)
        self.values = []
        for name in (
            i18n.text("Setpoint peak"),
            i18n.text("Duration"),
            i18n.text("Mean throttle"),
            i18n.text("Throttle range"),
            i18n.text("Setpoint RMS difference"),
        ):
            right.addWidget(caption(name, "muted"))
            value = paragraph("")
            right.addWidget(value)
            self.values.append(value)
        right.addStretch()
        self.reason = paragraph("")
        right.addWidget(self.reason)
        actions = QHBoxLayout()
        actions.addStretch()
        close = QPushButton(i18n.text("Back to maneuvers"))
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        actions.addWidget(close)
        layout.addLayout(actions)
        self.choice.currentIndexChanged.connect(self.draw)
        self.draw()

    def draw(self):
        index = self.choice.currentIndex()
        origin = self.selected
        other = self.others[index - 1] if index > 0 else None
        lines = []
        for label in self.labels:
            label.clear()
        for d in (origin, other):
            if d is None:
                continue
            line = profile(d)
            mark = "━━" if d.side == 0 else "┄┄"
            label = i18n.text("{0} Flight {1} · {2} s").format(
                f"{mark}", f"{d.side + 1}", f"{fmt(d.seconds, 3)}"
            )
            if line is None:
                label += i18n.text(" · not available")
            else:
                lines.append(line)
            self.labels[d.side].setText(label)
        self.show_timing(lines, origin, other)
        if other is None:
            self.status.setText(
                i18n.text(
                    "Stop alone · Choose a maneuver from the other flight to view the deviations."
                )
                if self.others
                else i18n.text("No stops to compare in the other flight on this axis.")
            )
            for label in self.values:
                label.setText("—")
            self.reason.setText(
                i18n.text(
                    "The curves represent the pilot’s controls. The gyro does not participate in this view."
                )
            )
            return
        retained = origin.partner == other.seconds and other.partner == origin.seconds
        self.status.setText(
            i18n.text(
                "Pair selected · These two stops count for a single correspondence."
            )
            if retained
            else i18n.text(
                "Manual comparison · These two stops are not matched together. The selection does not change the summary."
            )
        )
        a, b = (
            (origin.stop, other.stop) if origin.side == 0 else (other.stop, origin.stop)
        )
        result = compare(a, b, confirmed=True)
        for label, delta, limit, unit in zip(
            self.values[:3],
            (result.peak_pct, result.duration_ms, result.gas_points),
            LIMITS,
            ("%", "ms", "pts"),
            strict=True,
        ):
            label.setText(
                (
                    i18n.text("{0} {1}   /   limit {2} {3}").format(
                        f"{fmt(delta)}", f"{unit}", f"{limit:g}", f"{unit}"
                    )
                )
                if delta is not None
                else i18n.text("Not available")
            )
            label.setStyleSheet(
                "color:#ffc067"
                if delta is None or delta > limit + 1e-9
                else "color:#71dcbe"
            )
        self.values[3].setText(
            i18n.text("Flight 1 · {0}   /   Flight 2 · {1}").format(
                f"{REGIMES[a.gas_state]}", f"{REGIMES[b.gas_state]}"
            )
        )
        if len(lines) == 2:
            delta = lines[0].rows[0] - lines[1].rows[0]
            rms = float(np.sqrt(np.mean(delta**2)))
            self.values[4].setText(
                i18n.text("{0} °/s over 150 ms · indicative").format(f"{fmt(rms)}")
            )
        else:
            self.values[4].setText(i18n.text("Not available"))
        if result.refusals:
            reason = " · ".join(REASONS[k] for k in result.refusals)
        elif not a.inputs.series or not b.inputs.series:
            reason = i18n.text("Incomplete setpoints.")
        elif retained:
            reason = i18n.text("Sens, peak, duration and compatible throttle.")
        else:
            reason = i18n.text(
                "Criteria displayed compatible. Pair exclusions, response windows and other matches remain to be checked."
            )
        self.reason.setText(reason)

    def show_timing(self, lines, origin, other):
        profiles = sorted(
            (d for d in (origin, other) if d is not None), key=lambda d: d.side
        )
        markers = []
        text = []
        times = []
        for detail in profiles:
            result = release(detail.stop)
            mid = result.half_ms
            if mid is not None:
                markers.append((mid, detail.peak / 2, COLORS[detail.side]))
                times.append(mid)
            half = f"{fmt(mid)} ms" if mid is not None else "—"
            duration = (
                f"{fmt(result.duration_ms)} ms"
                if result.duration_ms is not None
                else "—"
            )
            text.append(
                i18n.text(
                    "Flight {0}   · 50% at {1}   · Duration from 80 to 20%  {2}"
                ).format(f"{detail.side + 1}", f"{half}", f"{duration}")
            )
        self.plot.show_profiles(lines, markers)
        if len(times) == 2 and origin.peak * other.peak > 0:
            delta = times[1] - times[0]
            if abs(delta) < 1:
                text.append(
                    i18n.text("The two 50% crossings are less than 1 ms apart.")
                )
            else:
                earlier = 1 if delta > 0 else 2
                text.append(
                    i18n.text(
                        "Flight {0} reaches 50% about {1} ms earlier relative to neutral."
                    ).format(f"{earlier}", f"{fmt(abs(delta))}")
                )
        if any("—" in line for line in text):
            text.append(
                i18n.text(
                    "Dash · Missing crossing, ambiguous timing or incomplete data."
                )
            )
        self.timing.setText("\n".join(text))
