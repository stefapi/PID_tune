"""Read-only review of the active personal calibration notebook."""

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..advisor.repeatability import review, sensitivity
from .maneuvers import table
from .navigation import caption
from .sensitivity import Sensitivity
from .stop_response import fill
from .welcome import paragraph
from .witnesses import AXIS_NAMES

METRICS = {
    "rebound": "Rebond °/s ↓",
    "error_rms": "Erreur RMS °/s ↓",
    "d_power": "Puissance D ↓",
    "margin_percent": "Marge moteur pts ↑",
}
LABELS = {
    "missing": "À compléter",
    "adverse": "Dégradation",
    "repeated": "Gain reproduit",
    "within": "Dans la variation A/A",
    "mixed": "Gain irrégulier",
}
ADVICE = {
    "adverse": "Dégradation observée. Examinez les lignes en orange avant de poursuivre.",
    "missing": "Bilan incomplet. Gardez vos réglages actuels.",
    "repeated": "Gain reproduit sur le critère principal. Aucune cible automatique.",
    "uncertain": "Gain non reproduit sur tous les essais et axes. Gardez vos réglages actuels.",
}


def interval(values):
    if not values:
        return "—"
    return " à ".join(
        f"{d:+.4g}".replace(".", ",") for d in sorted({min(values), max(values)})
    )


class Balance(QDialog):
    def __init__(self, assistant):
        super().__init__(assistant)
        self.book = assistant.book
        self.setWindowTitle("Bilan de calibration")
        self.resize(1060, 740)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        layout.addWidget(
            caption("RÉGLAGES   /   CALIBRATION PERSONNELLE   /   BILAN", "step")
        )
        line = QHBoxLayout()
        line.addWidget(caption(assistant.scope.text(), "cardTitle"))
        line.addStretch()
        line.addWidget(caption("Valeur B observée", "muted"))
        self.choice = QComboBox()
        self.choice.setAccessibleName("Valeur B observée")
        for value in sorted(
            self.book.values("calibration") | self.book.values("validation")
        ):
            self.choice.addItem(str(value), value)
        if not self.choice.count():
            self.choice.addItem("Aucune")
            self.choice.setEnabled(False)
        line.addWidget(self.choice)
        layout.addLayout(line)
        self.verdict = paragraph("")
        self.verdict.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:12px; color:#e4edfa"
        )
        layout.addWidget(self.verdict)
        self.counts = paragraph("")
        layout.addWidget(self.counts)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        measures = QWidget()
        content = QVBoxLayout(measures)
        self.tabs.addTab(measures, "Écarts par mesure")
        self.sensitivity = Sensitivity()
        self.tabs.addTab(self.sensitivity, "Influence des vols")
        self.grid = table(
            [
                "Axe",
                "Mesure",
                "A/A · max absolu",
                "Calibration B − A",
                "Validation B − A",
                "Lecture",
            ]
        )
        self.grid.verticalHeader().setDefaultSectionSize(35)
        self.grid.setAccessibleName("Comparaison à la variabilité naturelle")
        content.addWidget(self.grid, 1)
        content.addWidget(
            paragraph(
                "La première mesure de chaque axe est le critère principal. Les flèches indiquent le sens favorable. Les plages vont du minimum au maximum observé. Un gain doit dépasser le plus grand écart absolu A/A dans chaque essai. Une seule dégradation au-delà de cet écart déclenche une alerte."
            )
        )
        self.next_step = paragraph("")
        layout.addWidget(self.next_step)
        back = QPushButton("Retour aux essais")
        back.setObjectName("primary")
        back.clicked.connect(self.accept)
        line = QHBoxLayout()
        line.addStretch()
        line.addWidget(back)
        layout.addLayout(line)
        self.choice.currentIndexChanged.connect(self.draw)
        self.draw()

    def draw(self):
        result = review(self.book, self.choice.currentData())
        alerts = [r for r in result.rows if r.status == "adverse"]
        axes = {r.axis for r in alerts}
        rows = sorted(result.rows, key=lambda r: r.axis not in axes)
        advice = ADVICE[result.status]
        if alerts:
            first = alerts[0]
            advice = f"{AXIS_NAMES[first.axis]} · {METRICS[first.metric].rsplit(' ', 1)[0]} — {advice}"
        trials = sensitivity(self.book, self.choice.currentData())
        if not alerts and any(t.status == "adverse" for t in trials):
            advice = "Bilan fragile · Une dégradation apparaît au retrait d’une paire. Consultez « Influence des vols » avant de conclure."
        elif result.status == "repeated" and any(t.unsupported for t in trials):
            advice = "Gain observé · Une étape repose sur une seule paire. Consultez « Influence des vols » avant de conclure."
        self.verdict.setText(advice)
        self.grid.scrollToTop()
        a, b, c = result.counts
        self.counts.setText(
            f"Paires retenues    ·    Répétition A/A   {a}    ·    Calibration A/B   {b}    ·    Validation A/B   {c}    ·    Écartées du dossier   {self.book.stale}"
        )
        fill(
            self.grid,
            [
                [
                    AXIS_NAMES[r.axis],
                    METRICS[r.metric],
                    "—" if r.spread is None else f"{r.spread:.4g}".replace(".", ","),
                    interval(r.calibration),
                    interval(r.validation),
                    LABELS[r.status],
                ]
                for r in rows
            ],
        )
        for i, r in enumerate(rows):
            if r.primary:
                self.grid.item(i, 1).setForeground(QColor("#70acff"))
            if r.status == "adverse":
                self.grid.item(i, 5).setForeground(QColor("#ffc067"))
        if not a:
            text = "Commencez par deux vols aux réglages de référence."
        elif not b:
            text = "Ajoutez une calibration A/B avec un seul réglage modifié."
        elif not c:
            text = (
                "Reproduisez la même valeur B en validation sur deux autres fichiers."
            )
        else:
            text = "Ce bilan décrit les fichiers retenus. Il ne prouve pas la cause du changement."
        if a == 1:
            text += " Une seule paire A/A fournit un repère fragile. Ajoutez une répétition."
        self.next_step.setText(text)
        self.sensitivity.draw(trials, result, METRICS, LABELS)
