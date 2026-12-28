"""Read-only check of matched stops for the current calibration pair."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QVBoxLayout,
)

from ..advisor.multivol import coverage
from ..analysis.witnesses import LIMITS
from .analysis_dialog import AnalysisDialog, Worker
from .gesture_overlay import GestureOverlay
from .maneuvers import table
from .navigation import caption
from .stop_response import fill
from .welcome import paragraph
from .witnesses import AXIS_NAMES, REASONS

CAUSES = {
    **REASONS,
    "no_partner": "Aucun arrêt disponible en face sur cet axe",
    "mixed": "Critères différents selon les gestes comparés",
    "window": "Fenêtre de réponse inutilisable",
    "other_window": "Réponses correspondantes inutilisables",
    "taken": "Correspondances déjà utilisées",
    "peak": f"Écart de pic supérieur à {LIMITS[0]:g} %",
    "duration": f"Écart de durée supérieur à {LIMITS[1]:g} ms",
    "gas": f"Écart de gaz supérieur à {LIMITS[2]:g} points",
}


def decimal(value, digits=1):
    return "—" if value is None else f"{value:.{digits}f}".replace(".", ",")


class GestureCheck(AnalysisDialog):
    def __init__(self, assistant):
        super().__init__(assistant)
        self.setWindowTitle("Vérifier les gestes")
        self.resize(980, 760)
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
        if len(assistant.book.axes) > 1:
            self.grid.setMinimumHeight(190)
        layout.addWidget(self.grid, 1)
        controls = QHBoxLayout()
        self.title = caption("Détail des arrêts", "entryTitle")
        controls.addWidget(self.title)
        controls.addStretch()
        self.filter = QComboBox()
        self.filter.setAccessibleName("Filtrer les arrêts")
        self.filter.addItems(["Tous les arrêts", "Non appariés", "Appariés"])
        controls.addWidget(self.filter)
        layout.addLayout(controls)
        self.details = table(
            [
                "Vol",
                "Temps (s)",
                "Pic (°/s)",
                "Durée (ms)",
                "Gaz (%)",
                "Correspondance ou motif",
            ]
        )
        self.details.setAccessibleName("Détail des arrêts sur l’axe sélectionné")
        for i in range(5):
            self.details.horizontalHeader().setSectionResizeMode(
                i, QHeaderView.ResizeMode.ResizeToContents
            )
        self.details.verticalHeader().setDefaultSectionSize(34)
        layout.addWidget(self.details, 2)
        self.hint = paragraph("")
        layout.addWidget(self.hint)
        self.grid.currentCellChanged.connect(self.draw)
        self.filter.currentIndexChanged.connect(self.draw)
        self.details.currentCellChanged.connect(self.explain)
        self.shown = []
        layout.addWidget(
            paragraph(
                "Ce contrôle ne réserve aucun fichier. Les gestes sont vérifiés de nouveau lors de l’enregistrement de la paire."
            )
        )
        actions = QHBoxLayout()
        actions.addStretch()
        self.overlay = QPushButton("Comparer les gestes")
        self.overlay.setObjectName("primary")
        self.overlay.setEnabled(False)
        self.overlay.clicked.connect(self.show_overlay)
        self.details.cellDoubleClicked.connect(self.show_overlay)
        actions.addWidget(self.overlay)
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
        self.grid.setCurrentCell(0, 0)
        if any(r.issue for r in rows):
            text = "Paire incomplète. Vérifiez les voies enregistrées et recherchez des arrêts à vitesses et niveaux de gaz comparables."
        else:
            text = "Les gestes et mesures requis sont disponibles. Vérifiez les conditions de vol avant d’enregistrer la paire."
        self.message.setText(text)

    def draw(self, *_):
        i = self.grid.currentRow()
        if not self.worker.result or i < 0:
            return
        row = self.worker.result[i]
        mode = self.filter.currentIndex()
        self.shown = [
            d for d in row.details if not mode or (mode == 1) == bool(d.reasons)
        ]
        self.title.setText(
            f"{AXIS_NAMES[row.axis]} · Arrêts affichés {len(self.shown)} / {len(row.details)}"
        )
        rows = []
        for d in self.shown:
            text = " · ".join(CAUSES.get(k, "Consignes incomplètes") for k in d.reasons)
            if d.partner is not None:
                text = f"Apparié au vol {2 - d.side} à {decimal(d.partner, 3)} s"
            rows.append(
                [
                    str(d.side + 1),
                    decimal(d.seconds, 3),
                    decimal(d.peak),
                    decimal(d.duration),
                    decimal(d.gas),
                    text,
                ]
            )
        self.details.setCurrentCell(-1, -1)
        fill(self.details, rows)
        for j, d in enumerate(self.shown):
            self.details.item(j, 5).setForeground(
                QColor("#ffc067" if d.reasons else "#71dcbe")
            )
        self.details.scrollToTop()
        if rows:
            self.details.setCurrentCell(0, 0)
        else:
            self.hint.setText("Aucun arrêt à afficher pour cette sélection.")

    def show_overlay(self, *_):
        if not self.overlay.isEnabled():
            return
        row = self.worker.result[self.grid.currentRow()]
        dialog = GestureOverlay(self, row, self.shown[self.details.currentRow()])
        dialog.exec()
        dialog.deleteLater()

    def explain(self, index, *_):
        self.overlay.setEnabled(
            0 <= index < len(self.shown) and self.shown[index].stop is not None
        )
        if not 0 <= index < len(self.shown):
            return
        d = self.shown[index]
        reasons = set(d.reasons)
        if not reasons:
            hint = "Une paire apparaît deux fois, une fois par vol. Le signe du pic indique le sens de la consigne."
        elif reasons & {"excluded", "pair_excluded"}:
            hint = "Vérifiez les exclusions locales. Les gestes écartés ne sont pas réutilisés."
        elif reasons & {"window", "other_window"}:
            hint = "Vérifiez la continuité du journal et recherchez des arrêts sans contre-commande pendant les 150 ms suivantes."
        elif "taken" in reasons:
            hint = "Chaque arrêt ne sert qu’une fois. Recherchez davantage de gestes similaires dans l’autre vol."
        elif "no_partner" in reasons:
            hint = "Recherchez dans l’autre journal des arrêts en Acro libre sur le même axe."
        elif any(k.startswith("missing_") or k == "unknown_gas" for k in reasons):
            hint = (
                "Vérifiez la présence des consignes et des gaz dans les deux journaux."
            )
        else:
            hint = f"Comparez des gestes de même sens et régime de gaz. Écarts maximaux · pic {LIMITS[0]:g} %, durée {LIMITS[1]:g} ms, gaz {LIMITS[2]:g} points."
        self.hint.setText(hint)
