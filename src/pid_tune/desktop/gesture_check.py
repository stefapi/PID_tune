"""Read-only check of matched stops for the current calibration pair."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QPushButton, QVBoxLayout

from ..advisor.multivol import coverage
from .analysis_dialog import AnalysisDialog, Worker
from .maneuvers import table
from .navigation import caption
from .stop_response import fill
from .welcome import paragraph
from .witnesses import AXIS_NAMES


class GestureCheck(AnalysisDialog):
    def __init__(self, assistant):
        super().__init__(assistant)
        self.setWindowTitle("Vérifier les gestes")
        self.resize(900, 480)
        self.minimum = assistant.minimum.value()
        sessions = [f.log for f in assistant.pair]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        layout.addWidget(
            caption("RÉGLAGES   /   CALIBRATION PERSONNELLE   /   GESTES", "step")
        )
        layout.addWidget(caption(assistant.scope.text(), "cardTitle"))
        layout.addWidget(
            paragraph(
                "   →   ".join(f"{s['file']} · Session {s['index']}" for s in sessions)
            )
        )
        self.message = paragraph(
            "Recherche des arrêts comparables et contrôle des marges moteur…"
        )
        self.message.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:12px; color:#e4edfa"
        )
        layout.addWidget(self.message)
        self.grid = table(
            ["Axe", "Appariés / requis", "Manquants", "Contrôle des mesures"]
        )
        self.grid.setAccessibleName("Gestes appariés par axe")
        header = self.grid.horizontalHeader()
        for i in range(3):
            header.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        self.grid.verticalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.grid.verticalHeader().setMinimumSectionSize(44)
        layout.addWidget(self.grid, 1)
        layout.addWidget(
            paragraph(
                "Ce contrôle ne réserve aucun fichier. Les gestes sont vérifiés de nouveau lors de l’enregistrement de la paire."
            )
        )
        actions = QHBoxLayout()
        actions.addStretch()
        self.close_button = QPushButton("Annuler")
        self.close_button.clicked.connect(self.reject)
        actions.addWidget(self.close_button)
        layout.addLayout(actions)
        self.worker = Worker(
            self, coverage, assistant.cache, sessions, assistant.book.axes, self.minimum
        )
        self.worker.finished.connect(self.finish)

    def finish(self):
        if not self.close_button.isEnabled():
            self.reject()
            return
        self.close_button.setText("Retour aux essais")
        rows = self.worker.result
        if not rows:
            self.message.setText(self.worker.error or "Vérification interrompue.")
            return
        fill(
            self.grid,
            [
                [
                    AXIS_NAMES[r.axis],
                    f"{r.count if r.count is not None else '—'} / {self.minimum}",
                    str(max(0, self.minimum - r.count)) if r.count is not None else "—",
                    r.issue or "Mesures complètes",
                ]
                for r in rows
            ],
        )
        for i, r in enumerate(rows):
            self.grid.item(i, 3).setForeground(
                QColor("#ffc067" if r.issue else "#71dcbe")
            )
        if any(r.issue for r in rows):
            text = "Paire incomplète. Vérifiez les voies enregistrées et recherchez des arrêts à vitesses et niveaux de gaz comparables."
        else:
            text = "Les gestes et mesures requis sont disponibles. Vérifiez les conditions de vol avant d’enregistrer la paire."
        self.message.setText(text)
