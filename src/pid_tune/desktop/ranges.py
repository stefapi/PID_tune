"""Recorded evidence and reviewed targets are deliberately shown separately."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHeaderView, QVBoxLayout, QWidget

from ..advisor.filters import STAGES, envelope
from ..advisor.gains import KEYS
from ..advisor.multivol import audit
from ..analysis.chain import chain
from .before_after import number
from .maneuvers import table
from .stop_response import fill
from .welcome import paragraph

STATUS = {
    "active": "Vol actif · hors essais",
    "duplicate": "Fichier déjà utilisé",
    "hardware": "Matériel différent ou inconnu",
    "firmware": "Firmware, carte ou cadence",
    "missing": "Valeur absente ou inactive",
    "multiple": "Autres réglages modifiés",
    "incomplete": "Configuration non comparable",
    "dynamic": "Filtre non modélisable",
    "outside": "Hors limites de simulation",
    "isolated": "Un seul changement relevé",
    "repeat": "Réglages enregistrés identiques",
}


class RangePanel(QWidget):
    def __init__(self, history, view):
        super().__init__()
        self.active = history.active.key
        row = view.rows[view.grid.currentRow()]
        self.key = row.key
        self.axis = view.axis.currentData()
        self.parameter = (
            KEYS[self.key].format(axis=self.axis)
            if self.key in KEYS
            else self.key + "_static_hz"
        )
        self.flights = [f for f in history.flights if f.key in history.live]
        self.steps = audit(self.flights, self.active, self.parameter)
        self.view = view
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.grid = table(
            ["Vol · Session", "Valeur", "Écart", "Gestes", "Comparaison au vol actif"]
        )
        self.grid.setShowGrid(False)
        self.grid.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.grid.setStyleSheet(
            "QTableWidget {selection-background-color:#1b2c45;} QTableWidget::item {border-bottom:1px solid #273547; padding:6px;}"
        )
        self.grid.horizontalHeader().setMinimumSectionSize(96)
        self.grid.setAccessibleName("Qualification multivol des valeurs enregistrées")
        self.grid.verticalHeader().setDefaultSectionSize(42)
        for col in (1, 2, 3):
            self.grid.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        layout.addWidget(self.grid, 1)
        self.note = paragraph("")
        layout.addWidget(self.note)

    def draw(self, paired):
        base = self.steps[self.active].value
        rows = []
        repeated = []
        candidates = set()
        unit = " Hz" if self.key in STAGES else ""
        for f in self.flights:
            step = self.steps[f.key]
            stats = paired[f.key]
            value = step.value
            delta = (
                f"{value - base:+d}{unit}" if base and value and base != value else "—"
            )
            rows.append(
                (
                    f"{f.log['file']} · {f.log['index']}",
                    f"{value}{unit}" if value else "—",
                    delta,
                    str(stats.count),
                    STATUS[step.status],
                )
            )
            if stats.count and step.status == "repeat":
                repeated.append(stats.metrics[0])
            if stats.count and step.status == "isolated":
                candidates.add(value)
        fill(self.grid, rows)
        for i, f in enumerate(self.flights):
            if f.key == self.active:
                self.grid.setCurrentCell(i, 0)
            changes = self.steps[f.key].changes
            if changes:
                self.grid.item(i, 4).setToolTip(" · ".join(changes))
        notes = []
        if repeated:
            spread = [*repeated, paired[self.active].metrics[0]]
            notes.append(
                f"Rebond médian à réglages constants · {number(min(spread))} à {number(max(spread))} % sur {len(spread)} fichiers."
            )
        else:
            notes.append("Aucune répétition comparable à réglages constants.")
        if self.key in STAGES:
            stage = next(
                (s for s in chain(self.view.session).stages if s.key == self.key), None
            )
            if stage and stage.modeled:
                sim = envelope(stage)
                notes.append(
                    f"Simulation seule · {sim['lower']} à {sim['upper']} Hz. Une cible exige des essais validés sur les trois axes."
                )
            else:
                notes.append(
                    "Aucune simulation pour cette coupure dynamique, inactive ou inconnue."
                )
        notes.append(
            "Chaque valeur exige au minimum deux paires A/B indépendantes, une pour la calibration et une pour la validation. Le vol actif est exclu de ces essais."
        )
        self.note.setText(" ".join(notes))
        row = self.view.rows[self.view.grid.currentRow()]
        target = (
            "Aucune cible validée"
            if row.target == "—"
            else f"Cible validée · {row.target}"
        )
        observed = (
            ", ".join(str(v) for v in sorted(candidates)) + unit
            if candidates
            else "aucune"
        )
        return f"{target}   ·   {self.parameter}\nValeurs testées sans autre changement enregistré · {observed}. Seuls les gestes communs sont retenus."
