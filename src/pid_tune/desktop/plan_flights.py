"""Find compatible imported sessions before running the paired measurement."""

from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..advisor.personal import candidate
from ..advisor.rules import parameter
from .maneuvers import table
from .navigation import caption
from .stop_response import fill
from .welcome import paragraph

REASONS = {
    "reference": "Référence réservée",
    "used": "Fichier déjà utilisé",
    "profile": "Vérifier dans Mes drones",
    "hardware": "Matériel différent",
    "firmware": "Version, carte ou fréquence différente",
    "multiple": "Autre réglage modifié",
    "incomplete": "Configuration non comparable",
    "missing": "Réglage manquant",
    "outside": "Hors plage étudiée",
    "dynamic": "Filtre non modélisable",
    "changed": "Réglages différents de A",
    "other": "Autre valeur B",
    "A": "Compatible avec A",
    "B": "Compatible avec B",
}


class PlanFlights(QWidget):
    def __init__(self, balance):
        super().__init__()
        self.balance = balance
        layout = QVBoxLayout(self)
        self.stage = paragraph("")
        layout.addWidget(self.stage)
        self.grid = table(["Journal et session", "Valeur enregistrée", "Disponibilité"])
        self.grid.setAccessibleName("Journaux importés pour le plan")
        self.grid.verticalHeader().setDefaultSectionSize(34)
        layout.addWidget(self.grid, 1)
        line = QHBoxLayout()
        self.a, self.b = QComboBox(), QComboBox()
        for box, name in ((self.a, "Vol A"), (self.b, "Second vol")):
            box.setAccessibleName(name)
            box.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            line.addWidget(caption(name, "muted"))
            line.addWidget(box, 1)
        self.use = QPushButton("Utiliser cette paire")
        self.use.setObjectName("primary")
        self.use.setStyleSheet(
            "QPushButton:disabled {background:#202c40; color:#98a8bf; border:1px solid #344057}"
        )
        self.use.clicked.connect(self.choose)
        line.addWidget(self.use)
        layout.addLayout(line)
        self.message = paragraph("")
        layout.addWidget(self.message)
        self.a.currentIndexChanged.connect(self.seconds)
        self.b.currentIndexChanged.connect(self.check)

    def draw(self, flights, role, value):
        self.role = role
        self.flights = flights
        self.stage.setText(self.balance.plan.decision)
        self.options = []
        rows = []
        with QSignalBlocker(self.a):
            self.a.clear()
            for i, f in enumerate(flights):
                book = self.balance.book
                status = candidate(book, f, role, value)
                p = parameter(f.log.get("parameters", {}), book.key)
                label = f"{f.log['file']} · {f.log['index']}"
                rows.append(
                    [
                        label,
                        str(p.value) if p.state == "present" else "—",
                        REASONS[status],
                    ]
                )
                if status == "A":
                    self.a.addItem(label, i)
                if status == ("A" if role == "repeat" else "B"):
                    self.options.append((i, label))
            # Prefer the first A with a distinct partner, independent of flight quality.
            hashes = {flights[k].key[0] for k, _ in self.options}
            if len(hashes) == 1:
                for j in range(self.a.count()):
                    if flights[self.a.itemData(j)].key[0] not in hashes:
                        self.a.setCurrentIndex(j)
                        break
        fill(self.grid, rows)
        for i, row in enumerate(rows):
            if row[2] in (REASONS["A"], REASONS["B"]):
                self.grid.item(i, 2).setForeground(QColor("#70acff"))
            self.grid.item(i, 0).setToolTip(f"{row[0]} · {flights[i].key[0][:12]}")
        self.seconds()

    def seconds(self):
        i = self.a.currentData()
        with QSignalBlocker(self.b):
            self.b.clear()
            for j, label in self.options:
                if i is not None and self.flights[i].key[0] != self.flights[j].key[0]:
                    self.b.addItem(label, j)
        self.check()

    def check(self):
        self.use.setEnabled(False)
        i, j = self.a.currentData(), self.b.currentData()
        if i is None or j is None:
            need = (
                "un vol A aux réglages de référence"
                if i is None
                else (
                    "un second fichier aux réglages de référence"
                    if self.role == "repeat"
                    else "un fichier B distinct avec le seul changement prévu"
                )
            )
            self.message.setText(
                f"Il manque {need}. Vérifiez les profils dans Mes drones ou réimportez la référence et les vols avec Ctrl+O."
            )
            return
        try:
            self.balance.book.check(
                self.flights[i], self.flights[j], self.role, self.balance.minimum
            )
        except ValueError as exc:
            self.message.setText(str(exc))
            return
        self.use.setEnabled(True)
        self.message.setText(
            "Réglages compatibles. Vérifiez les conditions de vol. L’analyse des gestes et l’enregistrement restent à lancer dans l’assistant."
        )

    def choose(self):
        self.check()
        if self.use.isEnabled():
            self.balance.selection = (
                self.role,
                tuple(self.flights[box.currentData()].key for box in (self.a, self.b)),
            )
            self.balance.accept()
