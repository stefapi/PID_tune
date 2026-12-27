"""Guided throttle-event evidence without inferring aerodynamic causality."""

import numpy as np
from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QTabBar, QVBoxLayout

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
        "Oscillation transitoire",
        "La vibration retombe après la variation de gaz. Ce passage est compatible avec du propwash, sans en établir la cause. Comparez plusieurs reprises avant de modifier les réglages.",
    ),
    "persistent": (
        "Oscillation prolongée",
        "La vibration reste élevée. Vérifiez si elle revient à gaz constants et examinez le bruit moteur avant d’attribuer cet écart au propwash.",
    ),
    "pilot": (
        "Commande simultanée",
        "Le pilote sollicite aussi cet axe. Comparez une reprise avec les manches proches du neutre.",
    ),
    "multiple": (
        "Variations rapprochées",
        "Plusieurs variations de gaz se chevauchent. Cherchez une variation isolée.",
    ),
    "unmatched": (
        "Témoins insuffisants",
        "Il faut au moins huit fenêtres calmes à gaz similaires pour distinguer cette hausse du bruit habituel.",
    ),
    "short": (
        "Suite indisponible",
        "La dernière fenêtre est incomplète ou irrégulière. Impossible de vérifier si la vibration retombe.",
    ),
    "background": (
        "Bruit de fond élevé",
        "La hausse ne se distingue pas suffisamment du bruit mesuré à gaz similaires.",
    ),
    "stable": (
        "Pas de hausse marquée",
        "La puissance après la variation ne franchit pas le seuil de détection. Cela ne permet pas d’exclure le propwash.",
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
        self.setWindowTitle("Propwash · Variations de gaz")
        self.resize(1050, 760)
        self.worker = Worker(self, analyze, cache, session)
        self.worker.finished.connect(self.finished_analysis)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)
        layout.addWidget(caption("DIAGNOSTIC   /   PROPWASH", "step"))
        layout.addWidget(
            caption("Le drone oscille-t-il après une variation de gaz ?", "cardTitle")
        )
        layout.addWidget(
            paragraph(
                f"{session['file']} · Session {session['index']} · Puissance du gyroscope entre 20 et 90 Hz en (°/s)²"
            )
        )
        self.mode = QTabBar()
        for key in AXES:
            self.mode.addTab(AXIS_NAMES[key])
        self.mode.setCurrentIndex(AXES.index(axis) if axis in AXES else 0)
        self.mode.setEnabled(False)
        layout.addWidget(self.mode)
        self.message = paragraph(
            "Recherche des variations de gaz et des fenêtres témoins…"
        )
        self.message.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:12px; color:#e4edfa"
        )
        layout.addWidget(self.message)
        line = QHBoxLayout()
        self.direction = QComboBox()
        self.direction.addItems(
            ["Toutes les variations", "Reprises de gaz", "Baisses de gaz"]
        )
        self.direction.setAccessibleName("Sens de variation des gaz")
        self.direction.setEnabled(False)
        line.addWidget(self.direction)
        self.picker = QComboBox()
        self.picker.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.picker.setAccessibleName("Passage à examiner")
        line.addWidget(self.picker, 1)
        self.count = caption("", "muted")
        line.addWidget(self.count)
        layout.addLayout(line)
        cards = QHBoxLayout()
        self.fields = []
        for title in ("Avant", "Après", "Suite", "Fond à gaz similaires"):
            box = card(cards, title, 1)
            value = caption("—", "title")
            detail = caption("", "muted")
            box.addWidget(value)
            box.addWidget(detail)
            self.fields.append((value, detail))
        layout.addLayout(cards)
        self.legend = QHBoxLayout()
        for name, color in zip(
            ("●  Consigne", "●  Gyroscope", "●  Gaz"), COLORS, strict=True
        ):
            legend = caption(name, "entryTitle")
            legend.setStyleSheet(f"color:{color}")
            self.legend.addWidget(legend)
        self.legend.addStretch()
        self.level = caption("", "muted")
        self.legend.addWidget(self.level)
        layout.addLayout(self.legend)
        self.plot = ThrottlePlot()
        self.plot.setAccessibleName("Consigne, gyroscope et gaz autour de la variation")
        layout.addWidget(self.plot, 1)
        self.note = paragraph("")
        layout.addWidget(self.note)
        self.close_button = QPushButton("Annuler")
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
        self.count.setText(f"Transitoires · {hits} / {len(self.rows)}")
        selected = self.picker.currentData()
        with QSignalBlocker(self.picker):
            self.picker.clear()
            for row in self.rows:
                delta = ("+" if row.change > 0 else "") + number(row.change)
                self.picker.addItem(
                    f"{number(row.seconds)} s   ·   {delta} pts de gaz   ·   {LABELS[row.status][0]}",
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
                "Aucune variation exploitable pour cet axe et ce sens. Vérifiez les données, les exclusions et la durée des passages."
            )
            self.plot.display([], (), "", "Aucune courbe disponible")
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
                "−250 à 0 ms",
                "0 à 250 ms",
                "250 à 500 ms",
                f"{r.controls} fenêtres témoins",
            ),
            strict=True,
        ):
            field.setText(number(n) if n is not None else "—")
            detail.setText(text)
        self.level.setText(f"Gaz moyens après · {number(r.gas)} %")
        blank = np.full_like(r.time_ms, np.nan)
        self.plot.display(
            [
                Series(r.time_ms, (r.requested, blank)),
                Series(r.time_ms, (r.measured, blank), COLORS[1]),
                Series(r.time_ms, (blank, r.throttle), COLORS[2]),
            ],
            ("Axe °/s", "Gaz %"),
            "ms",
            "",
            bounds=(-250, 500 if r.late is not None else 250),
        )
        self.note.setText(
            f"À 0 ms, les gaz ont varié d’au moins 20 points en 200 ms. Puissance de la consigne avant et après · {number(r.command[0])} → {number(r.command[1])} (°/s)². Le fond correspond au 75ᵉ percentile des fenêtres calmes à ±10 points de gaz."
        )
