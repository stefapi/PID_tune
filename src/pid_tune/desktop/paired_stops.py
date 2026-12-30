"""A/B inspection at native time with a common measurement horizon."""

import numpy as np
from PySide6.QtCore import QThread
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QPushButton, QVBoxLayout

from pid_tune import i18n

from ..analysis.paired_stops import align, read_side
from .maneuvers import table
from .response import label
from .series import COLORS, Curves, Series
from .stop_response import ENDS, fill

METRICS = {
    "maximum_deg": i18n.text("Residual rotation"),
    "maximum_ms": i18n.text("Maximum Instant"),
    "return_deg": i18n.text("Return"),
    "overshoot_deg": i18n.text("Overshoot"),
    "inverse_dps": i18n.text("Inverse peak"),
    "inverse_ms": i18n.text("Instant reverse peak"),
    "settled_ms": i18n.text("Stabilization"),
    "rms": i18n.text("RMS error"),
    "margin": i18n.text("Motor Margin"),
}
LIMITS = {
    "unobserved": i18n.text("Not measured"),
    "axis": i18n.text("Different axes"),
    "direction": i18n.text("Opposite directions"),
    "duration": i18n.text("Different durations"),
    "motors": i18n.text("Different motors"),
    "method": i18n.text("Different methods"),
}


class PairWorker(QThread):
    def __init__(self, cache, sides, reasons):
        super().__init__()
        self.cache = cache
        self.sides = sides
        self.reasons = reasons
        self.error = ""
        self.result = None

    def run(self):
        try:
            sides = []
            for session, stop in self.sides:
                if self.isInterruptionRequested():
                    return
                sides.append(read_side(self.cache, session, stop))
            self.result = align(*sides, self.reasons)
        except (ValueError, OSError, KeyError) as exc:
            self.error = str(exc)


class PairPlot(Curves):
    def background_guides(self, p, left, width, start, end):
        x = left + round(width * (-start) / (end - start))
        limit = left + round(width * (self.horizon - start) / (end - start))
        p.fillRect(x, 0, limit - x, self.height() - 26, QColor("#193442"))
        p.fillRect(limit - 1, 0, 2, self.height() - 26, QColor("#acb9ce"))


def lines(side, color, start, end):
    t = side.response.trace
    mask = (t.time_ms >= start) & (t.time_ms <= end)
    times, target, gyro = t.time_ms[mask], t.target[mask], t.gyro[mask]
    if start == 0:
        # The boundary may lie between samples or at a new command.
        times = t.observed_ms
        target = np.r_[target[: len(times) - 1], t.end_target]
        gyro = np.r_[gyro[: len(times) - 1], t.end_gyro]
    missing = np.full(len(times), np.nan)
    # The integral ends at the common boundary, including its interpolated endpoint.
    return [
        Series(times, (target, missing), color, dashed=True),
        Series(times, (gyro, missing), color),
        Series(t.observed_ms, (np.full(len(t.integral), np.nan), t.integral), color),
    ]


class PairDialog(QDialog):
    def __init__(self, parent, cache, sides, reasons=(), warnings=()):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Responses after cessation · comparison A/B"))
        self.resize(1150, 830)
        self.pair = None
        self.warnings = warnings
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.info = label()
        self.info.setText(i18n.text("Reading responses at the native sample rate…"))
        controls.addWidget(self.info, 1)
        self.overlay = QCheckBox(i18n.text("Overlay"))
        self.zoom = QCheckBox(i18n.text("Common Horizon alone"))
        self.swap = QPushButton(i18n.text("Reverse A/B"))
        self.swap.clicked.connect(self.invert)
        for box in (self.overlay, self.zoom):
            box.toggled.connect(self.refresh)
            controls.addWidget(box)
        controls.addWidget(self.swap)
        self.swap.setEnabled(False)
        self.legend = label()
        layout.addWidget(self.legend)
        charts = QHBoxLayout()
        self.plots = [PairPlot(), PairPlot()]
        for chart in self.plots:
            charts.addWidget(chart)
        layout.addLayout(charts, 1)
        self.grid = table(
            [
                i18n.text("Measurement"),
                i18n.text("Unit"),
                "A",
                "B",
                "B − A",
            ]
        )
        self.grid.verticalHeader().setDefaultSectionSize(27)
        layout.addWidget(self.grid, 1)
        self.note = label()
        layout.addWidget(self.note)
        close = QPushButton(i18n.text("Back to references"))
        close.clicked.connect(self.reject)
        layout.addWidget(close)
        self.worker = PairWorker(cache, sides, reasons)
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def done(self, result):
        if self.worker:
            self.worker.requestInterruption()
            self.worker.wait()
        super().done(result)

    def complete(self):
        job = self.worker
        self.worker = None
        self.pair = job.result
        job.deleteLater()
        if self.pair is None:
            self.info.setText(i18n.text("Comparison not available · ") + job.error)
            return
        self.swap.setEnabled(True)
        self.refresh()

    def invert(self):
        self.pair = self.pair.swapped()
        self.refresh()

    def refresh(self):
        if not self.pair:
            return
        a, b = self.pair.a, self.pair.b
        h = a.response.duration_ms
        summary = i18n.text("Common Horizon {0} ms").format(f"{h:.3f}")
        if h < 250:
            summary += i18n.text(" · reduced, recalculated measures")
        if self.pair.refusals:
            summary = i18n.text("Different conditions · manual selection · ") + summary
        self.info.setText(summary)

        def description(key, color, side):
            identity = side.stop.identity
            return i18n.text("{0} ({1}) · {2} · {3} s · {4} · {5} at {6} ms").format(
                f"{key}",
                f"{color}",
                f"{side.file}",
                f"{side.relative_s:.6f}",
                f"{identity.axis}",
                f"{ENDS[side.end]}",
                f"{side.duration_ms:.3f}",
            )

        self.legend.setText(
            description("A", "turquoise", a) + "\n" + description("B", "orange", b)
        )
        start, end = (0, h) if self.zoom.isChecked() else (-150, 250)
        groups = [lines(side, color, start, end) for side, color in zip((a, b), COLORS)]
        together = self.overlay.isChecked()
        self.plots[1].setVisible(not together)
        for i, plot in enumerate(self.plots):
            plot.horizon = h
            plot.scale_lines = groups[0] + groups[1]
            plot.display(
                plot.scale_lines if together else groups[i],
                (
                    i18n.text("Speed °/s"),
                    i18n.text("Deviation °"),
                ),
                "ms",
                "",
                (start, end),
            )

        def number(value):
            return "—" if value is None else f"{value:.3f}"

        fill(
            self.grid,
            [
                (
                    METRICS[m.key],
                    m.unit,
                    number(m.a),
                    number(m.b),
                    f"{m.delta:+.3f}" if m.delta is not None else LIMITS[m.reason],
                )
                for m in self.pair.metrics
            ],
        )
        notes = [
            i18n.text(
                "Dotted · set. Full stroke · gyro then integrated spread oriented. Colored area · common measurement from return to neutral."
            )
        ]
        if a.stop.plateau or b.stop.plateau:
            notes.append(i18n.text("Capped peak · duration of ambiguous maneuver."))
        if self.warnings:
            notes.append(" · ".join(self.warnings))
        self.note.setText("\n".join(notes))
