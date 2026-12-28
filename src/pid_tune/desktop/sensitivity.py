"""Show which independent flight pairs influence the calibration review."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHeaderView, QVBoxLayout, QWidget

from .maneuvers import table
from .stop_response import fill
from .welcome import paragraph
from .witnesses import AXIS_NAMES

ROLES = {
    "repeat": "Répétition A/A",
    "calibration": "Calibration A/B",
    "validation": "Validation A/B",
}
STATUS = {
    "repeated": "Gain reproduit",
    "adverse": "Dégradation",
    "uncertain": "Gain incertain",
    "missing": "À compléter",
}


def source(f):
    return f"{f['name']} · {f['index']}"


class Sensitivity(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(
            paragraph(
                "Chaque ligne recalcule le bilan sans une paire entière, sur tous les axes. Les fichiers restent enregistrés. Le verdict du dossier complet reste prioritaire."
            )
        )
        self.summary = paragraph("")
        self.summary.setStyleSheet(
            "background:#131c29; border-radius:8px; padding:10px; color:#e4edfa"
        )
        layout.addWidget(self.summary)
        self.grid = table(
            [
                "Paire retirée",
                "Premier vol",
                "Second vol",
                "Sans la paire",
                "Effet du retrait",
            ]
        )
        self.grid.setAccessibleName("Sensibilité du bilan au retrait de chaque paire")
        self.grid.verticalHeader().setDefaultSectionSize(40)
        self.grid.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        layout.addWidget(self.grid, 1)
        self.detail = paragraph("")
        layout.addWidget(self.detail)
        self.grid.currentCellChanged.connect(self.describe)

    def draw(self, trials, baseline, metrics, labels):
        self.metrics = metrics
        self.labels = labels
        self.trials = trials
        rows = []
        changed = unavailable = 0
        for trial in self.trials:
            if trial.unsupported:
                effect = "Étape manquante"
                unavailable += 1
            elif trial.status != baseline.status:
                effect = "Verdict modifié"
                changed += 1
            elif trial.changes:
                effect = "Lecture modifiée"
            else:
                effect = "Lecture identique"
            rows.append(
                [
                    ROLES[trial.entry["role"]],
                    *map(source, trial.entry["files"]),
                    STATUS[trial.status],
                    effect,
                ]
            )
        self.grid.clearSelection()
        self.grid.setCurrentCell(-1, -1)
        fill(self.grid, rows)
        for i, trial in enumerate(self.trials):
            for j, f in enumerate(trial.entry["files"], 1):
                self.grid.item(i, j).setToolTip(f"{source(f)} · {f['sha'][:12]}")
            if trial.status == "adverse":
                self.grid.item(i, 3).setForeground(QColor("#ffc067"))
            if not trial.unsupported and trial.status != baseline.status:
                self.grid.item(i, 4).setForeground(QColor("#ffc067"))
        if not rows:
            text = "Complétez la répétition A/A, la calibration et la validation de cette valeur pour examiner leur influence."
            self.detail.clear()
        else:
            text = f"Retraits simulés · {len(rows)}     Verdict modifié · {changed}     Dossier incomplet après retrait · {unavailable}"
            if unavailable:
                text += "\nPour conserver toutes les étapes après chaque retrait, il faut au moins deux paires par étape."
            elif not changed:
                text += "\nLe verdict résiste à chaque retrait individuel. Cela ne garantit pas sa validité statistique."
            first = next(
                (
                    i
                    for i, t in enumerate(self.trials)
                    if not t.unsupported and t.status != baseline.status
                ),
                0,
            )
            self.grid.setCurrentCell(first, 0)
        self.summary.setText(text)

    def describe(self, index, *_):
        if index < 0 or index >= len(self.trials):
            return
        trial = self.trials[index]
        if trial.unsupported:
            text = f"Le retrait supprime la seule paire de l’étape « {ROLES[trial.entry['role']]} ». La comparaison est incomplète."
        elif trial.changes:
            text = "Après retrait · " + "   /   ".join(
                f"{AXIS_NAMES[r.axis]} · {self.metrics[r.metric]} · {self.labels[r.status]}"
                for r in trial.changes
            )
        else:
            text = "Le retrait ne change aucune conclusion par mesure. Les écarts numériques peuvent varier."
        self.detail.setText(text)
