"""Inspect measured responses and boundaries independently of diagnoses."""

import numpy as np
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
)

from pid_tune import i18n

from .maneuvers import number, table
from .response import label
from .series import COLORS, Curves, Series

ENDS = {
    "command": i18n.text("new directive"),
    "segment": i18n.text("end of segment"),
    "break": i18n.text("cutoff"),
    "end": i18n.text("end of session"),
    "missing": i18n.text("missing samples"),
    "horizon": i18n.text("complete horizon"),
}
REFUSALS = {
    "nyquist": i18n.text("Lack of or unknown attendance"),
    "missing": i18n.text("Missing signal"),
    "short": i18n.text("Context too short"),
    "clock": i18n.text("Irregular clock"),
}


def status(e):
    if e.kind == "stop":
        r = e.response
        if not r:
            return i18n.text("Not available")
        return (i18n.text("Complete") if r.complete else i18n.text("Partial")) + (
            i18n.text(" · peak ≥ 10 ms") if r.inverse_held else ""
        )
    if e.bands:
        return f"{sum(not b.reason for b in e.bands)}/3 {i18n.text('axes')}"
    return "—"


def fill(grid, rows):
    grid.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            cell = QTableWidgetItem(value)
            cell.setToolTip(value)
            grid.setItem(i, j, cell)


class StopPlot(Curves):
    def __init__(self, r):
        super().__init__()
        self.r = r
        self.setMinimumHeight(260)

    def background_guides(self, p, left, width, start, end):
        def x(ms):
            return int(left + width * (ms - start) / (end - start))

        height = self.height() - 26
        p.fillRect(x(0), 0, x(self.r.duration_ms) - x(0), height, QColor("#193442"))
        p.fillRect(x(self.r.duration_ms) - 1, 0, 2, height, QColor("#ffba62"))
        for ms, color in (
            (self.r.maximum_ms, "#5de0cb"),
            (self.r.inverse_ms, "#baabff"),
        ):
            if ms is not None:
                p.fillRect(x(ms) - 1, 0, 2, 6, QColor(color))


class ResponseDialog(QDialog):
    def __init__(self, parent, e, names):
        super().__init__(parent)
        self.resize(970, 695 if e.response else 350)
        self.setWindowTitle(
            i18n.text("Response after cessation")
            if e.response
            else i18n.text("Change in throttle")
        )
        layout = QVBoxLayout(self)
        title = label()
        title.setObjectName("eyebrow")
        title.setText(
            i18n.text("{0} · t₀ {1} s · frame {2} · passage {3}").format(
                f"{names[e.axis]}",
                f"{e.at_us / 1000000.0:.6f}",
                f"{e.anchor}",
                f"{e.passage}",
            )
        )
        layout.addWidget(title)
        self.summary = label()
        layout.addWidget(self.summary)
        if e.response:
            self.stop(layout, e.response)
        else:
            self.throttle(layout, e, names)
        row = QHBoxLayout()
        row.addStretch()
        self.open_button = QPushButton(i18n.text("Open in Curves"))
        self.open_button.clicked.connect(self.accept)
        row.addWidget(self.open_button)
        close = QPushButton(i18n.text("Close"))
        close.clicked.connect(self.reject)
        row.addWidget(close)
        layout.addLayout(row)

    def stop(self, layout, r):
        self.r = r
        reason = ENDS[r.end]
        if r.command is not None:
            reason += f" {r.command:+.1f} °/s"
        stable = (
            number(r.settled_ms) + " ms"
            if r.settled_ms is not None
            else (
                i18n.text("not observed at 250 ms")
                if r.complete
                else i18n.text("missed observation")
            )
        )
        inverse = f"{r.inverse_dps:.1f} °/s"
        if r.inverse_ms is not None:
            inverse += i18n.text(" at {0} ms · setpoint {1} °/s").format(
                f"{r.inverse_ms:.1f}", f"{r.target_at_peak:+.1f}"
            )
        verdict = (
            i18n.text("candidate bounce")
            if r.rebound
            else i18n.text("bouncing criterion not met")
        )
        if r.opposing_input and r.inverse_held:
            verdict = i18n.text("already reversed · rebound not isolated")
        self.summary.setText(
            (
                i18n.text(
                    "{0} · 0 to {1} ms · {2} · RMS error {3} °/s\nResidual rotation {4}° at {5} ms · return {6}° · integrated exceedance {7}°\nInverse peak {8} · stabilization {9} · "
                ).format(
                    f"{(i18n.text('Full measure') if r.complete else i18n.text('Partial measure'))}",
                    f"{r.duration_ms:.1f}",
                    f"{reason}",
                    f"{r.rms:.1f}",
                    f"{r.maximum_deg:.2f}",
                    f"{r.maximum_ms:.1f}",
                    f"{r.return_deg:.2f}",
                    f"{r.overshoot_deg:.2f}",
                    f"{inverse}",
                    f"{stable}",
                )
            )
            + verdict
        )
        tools = QHBoxLayout()
        key = label()
        key.setText(
            i18n.text(
                "Turquoise setpoint · gyro in orange · blue background on measurement · time relative to t0"
            )
        )
        tools.addWidget(key, 1)
        self.zoom = QComboBox()
        self.zoom.addItems(
            [
                i18n.text("Whole context"),
                i18n.text("Measure alone"),
            ]
        )
        tools.addWidget(self.zoom)
        self.motor = QComboBox()
        self.motor.addItem(i18n.text("All motors"))
        for motor in r.trace.motors:
            self.motor.addItem(motor, motor)
        tools.addWidget(self.motor)
        layout.addLayout(tools)
        self.plot = StopPlot(r)
        layout.addWidget(self.plot, 1)
        self.zoom.currentIndexChanged.connect(self.draw)
        self.motor.currentIndexChanged.connect(self.draw)
        self.draw()
        note = label()
        margin = (
            (i18n.text("Minimum margin {0} %").format(f"{r.margin:.2f}"))
            if r.margin is not None
            else i18n.text("Unknown motor margin")
        )
        note.setText(
            margin
            + " · "
            + (
                i18n.text("simultaneous limits")
                if r.simultaneous
                else f"{len(r.contacts)} contact(s) ≥ 10 ms"
            )
            + i18n.text(" · Motor control does not measure thrust.")
        )
        layout.addWidget(note)
        self.grid = table(
            [
                i18n.text("Motor"),
                i18n.text("Limit"),
                i18n.text("Start ms"),
                i18n.text("End ms"),
                i18n.text("Duration ms"),
                i18n.text("Margin%"),
            ]
        )
        fill(
            self.grid,
            [
                (
                    c.motor,
                    i18n.text("Low") if c.side == "low" else i18n.text("High"),
                    number(c.start_ms),
                    number(c.end_ms),
                    number(c.end_ms - c.start_ms),
                    number(c.minimum, 2),
                )
                for c in r.contacts
            ],
        )
        self.grid.setFixedHeight(110)
        self.grid.setVisible(bool(r.contacts))
        self.grid.currentCellChanged.connect(self.focus_motor)
        layout.addWidget(self.grid)

    def focus_motor(self, row, *_):
        if row >= 0:
            self.motor.setCurrentText(self.r.contacts[row].motor)

    def draw(self):
        t = self.r.trace
        view = slice(None)
        if self.zoom.currentIndex():
            view = slice(
                t.time_ms.searchsorted(0),
                t.time_ms.searchsorted(
                    self.r.duration_ms,
                    side="right" if self.r.end != "command" else "left",
                ),
            )
        times = t.time_ms[view]
        blank = np.full_like(times, np.nan)
        empty = np.full_like(t.observed_ms, np.nan)
        lines = [
            Series(
                times, (t.target[view], t.target[view] - t.gyro[view], blank, blank)
            ),
            Series(times, (t.gyro[view], blank, blank, blank), COLORS[1]),
            Series(t.observed_ms, (empty, empty, t.integral, empty)),
        ]
        for i, (key, motor) in enumerate(t.motors.items()):
            if self.motor.currentIndex() and key != self.motor.currentText():
                continue
            lines.append(
                Series(
                    times,
                    (blank, blank, blank, motor[view]),
                    (*COLORS, "#ff8ba2")[i % 4],
                )
            )
        self.plot.display(
            lines,
            (
                i18n.text("Axis °/s"),
                i18n.text("Error °/s"),
                i18n.text("Total °"),
                i18n.text("Motors%"),
            ),
            "ms",
            "",
        )

    def throttle(self, layout, e, names):
        self.summary.setText(
            i18n.text(
                "Change in {0} points · power 20–90 Hz in (°/s)² · windows of 250 ms on either side of t0"
            ).format(f"{e.direction * e.amplitude:+.1f}")
        )
        self.grid = table(
            [
                i18n.text("Axis"),
                i18n.text("Gyro before"),
                i18n.text("Gyro after"),
                i18n.text("Setpoint before"),
                i18n.text("Setpoint after"),
                i18n.text("Observation"),
            ]
        )
        rows = []
        for band in e.bands:
            if band.reason:
                rows.append(
                    (names[band.axis], "—", "—", "—", "—", REFUSALS[band.reason])
                )
            else:
                rows.append(
                    (
                        names[band.axis],
                        *(number(v, 2) for v in (*band.gyro, *band.target)),
                        i18n.text("Gyro up")
                        if band.gyro[1] > band.gyro[0]
                        else i18n.text("No increase"),
                    )
                )
        fill(self.grid, rows)
        layout.addWidget(self.grid, 1)
        note = label()
        note.setText(
            i18n.text(
                "An increase can accompany a pilot’s command. It is not enough to identify propwash."
            )
        )
        layout.addWidget(note)
