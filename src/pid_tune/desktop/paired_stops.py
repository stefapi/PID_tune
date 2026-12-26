"""A/B inspection at native time with a common measurement horizon."""

import numpy as np
from PySide6.QtCore import QThread
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QPushButton, QVBoxLayout

from ..analysis.paired_stops import align, read_side
from .maneuvers import table
from .response import label
from .series import COLORS, Curves, Series
from .stop_response import ENDS, fill

METRICS = {
    "maximum_deg": "Rotation résiduelle",
    "maximum_ms": "Instant du maximum",
    "return_deg": "Retour",
    "overshoot_deg": "Dépassement",
    "inverse_dps": "Pic inverse",
    "inverse_ms": "Instant du pic inverse",
    "settled_ms": "Stabilisation",
    "rms": "Erreur RMS",
    "margin": "Marge moteur",
}
LIMITS = {
    "unobserved": "Non mesuré",
    "axis": "Axes différents",
    "direction": "Sens opposés",
    "duration": "Durées différentes",
    "motors": "Moteurs différents",
    "method": "Méthodes différentes",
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
        self.setWindowTitle("Réponses après arrêt · comparaison A/B")
        self.resize(1150, 830)
        self.pair = None
        self.warnings = warnings
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.info = label()
        self.info.setText("Lecture des réponses sur les trames natives…")
        controls.addWidget(self.info, 1)
        self.overlay = QCheckBox("Superposer")
        self.zoom = QCheckBox("Horizon commun seul")
        self.swap = QPushButton("Inverser A/B")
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
        self.grid = table(["Mesure", "Unité", "A", "B", "B − A"])
        self.grid.verticalHeader().setDefaultSectionSize(27)
        layout.addWidget(self.grid, 1)
        self.note = label()
        layout.addWidget(self.note)
        close = QPushButton("Retour aux témoins")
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
            self.info.setText("Comparaison indisponible · " + job.error)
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
        summary = f"Horizon commun {h:.3f} ms"
        if h < 250:
            summary += " · réduit, mesures recalculées"
        if self.pair.refusals:
            summary = "Conditions différentes · sélection manuelle · " + summary
        self.info.setText(summary)

        def description(key, color, side):
            identity = side.stop.identity
            return f"{key} ({color}) · {side.file} · {side.relative_s:.6f} s · {identity.axis} · {ENDS[side.end]} à {side.duration_ms:.3f} ms"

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
                ("Vitesse °/s", "Écart °"),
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
            "Pointillé · consigne. Trait plein · gyro puis écart intégré orienté. Zone colorée · mesure commune à partir du retour au neutre."
        ]
        if a.stop.plateau or b.stop.plateau:
            notes.append("Pic plafonné · durée du geste ambiguë.")
        if self.warnings:
            notes.append(" · ".join(self.warnings))
        self.note.setText("\n".join(notes))
