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

from .maneuvers import number, table
from .response import label
from .series import COLORS, Curves, Series

ENDS = {
    "command": "nouvelle consigne",
    "segment": "fin de segment",
    "break": "coupure",
    "end": "fin de session",
    "missing": "échantillons manquants",
    "horizon": "horizon complet",
}
REFUSALS = {
    "nyquist": "Cadence insuffisante ou inconnue",
    "missing": "Signal manquant",
    "short": "Contexte trop court",
    "clock": "Horloge irrégulière",
}


def status(e):
    if e.kind == "stop":
        r = e.response
        if not r:
            return "Indisponible"
        return ("Complète" if r.complete else "Partielle") + (
            " · pic ≥ 10 ms" if r.inverse_held else ""
        )
    if e.bands:
        return f"{sum(not b.reason for b in e.bands)}/3 axes"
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
        self.setWindowTitle("Réponse après arrêt" if e.response else "Variation de gaz")
        layout = QVBoxLayout(self)
        title = label()
        title.setObjectName("eyebrow")
        title.setText(
            f"{names[e.axis]} · t₀ {e.at_us / 1e6:.6f} s · trame {e.anchor} · passage {e.passage}"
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
        self.open_button = QPushButton("Ouvrir dans Courbes")
        self.open_button.clicked.connect(self.accept)
        row.addWidget(self.open_button)
        close = QPushButton("Fermer")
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
            else ("non observée à 250 ms" if r.complete else "observation interrompue")
        )
        inverse = f"{r.inverse_dps:.1f} °/s"
        if r.inverse_ms is not None:
            inverse += (
                f" à {r.inverse_ms:.1f} ms · consigne {r.target_at_peak:+.1f} °/s"
            )
        verdict = "rebond candidat" if r.rebound else "critère de rebond non atteint"
        if r.opposing_input and r.inverse_held:
            verdict = "consigne déjà inversée · rebond non isolé"
        self.summary.setText(
            f"{'Mesure complète' if r.complete else 'Mesure partielle'} · 0 à {r.duration_ms:.1f} ms · {reason} · erreur RMS {r.rms:.1f} °/s\n"
            f"Rotation résiduelle {r.maximum_deg:.2f}° à {r.maximum_ms:.1f} ms · retour {r.return_deg:.2f}° · dépassement intégré {r.overshoot_deg:.2f}°\n"
            f"Pic inverse {inverse} · stabilisation {stable} · " + verdict
        )
        tools = QHBoxLayout()
        key = label()
        key.setText(
            "Consigne en turquoise · gyro en orange · fond bleu sur la mesure · temps relatif à t₀"
        )
        tools.addWidget(key, 1)
        self.zoom = QComboBox()
        self.zoom.addItems(["Contexte entier", "Mesure seule"])
        tools.addWidget(self.zoom)
        self.motor = QComboBox()
        self.motor.addItem("Tous les moteurs")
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
            f"Marge minimale {r.margin:.2f} %"
            if r.margin is not None
            else "Marge moteur inconnue"
        )
        note.setText(
            margin
            + " · "
            + (
                "bornes simultanées"
                if r.simultaneous
                else f"{len(r.contacts)} contact(s) ≥ 10 ms"
            )
            + " · la commande moteur ne mesure pas la poussée."
        )
        layout.addWidget(note)
        self.grid = table(
            ["Moteur", "Borne", "Début ms", "Fin ms", "Durée ms", "Marge %"]
        )
        fill(
            self.grid,
            [
                (
                    c.motor,
                    "Basse" if c.side == "low" else "Haute",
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
            lines, ("Axe °/s", "Erreur °/s", "Intégrale °", "Moteurs %"), "ms", ""
        )

    def throttle(self, layout, e, names):
        self.summary.setText(
            f"Variation de {e.direction * e.amplitude:+.1f} points · puissance 20–90 Hz en (°/s)² · fenêtres de 250 ms de part et d’autre de t₀"
        )
        self.grid = table(
            [
                "Axe",
                "Gyro avant",
                "Gyro après",
                "Consigne avant",
                "Consigne après",
                "Observation",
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
                        "Hausse gyro" if band.gyro[1] > band.gyro[0] else "Sans hausse",
                    )
                )
        fill(self.grid, rows)
        layout.addWidget(self.grid, 1)
        note = label()
        note.setText(
            "Une hausse peut accompagner une commande du pilote. Elle ne suffit pas à identifier du propwash."
        )
        layout.addWidget(note)
