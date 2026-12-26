"""Pairwise settings inspector shared by Drone Profiles and witness search."""

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from ..analysis.configuration import compare, fingerprints
from .maneuvers import table
from .response import label
from .stop_response import fill

GROUPS = {
    "session": "Session",
    "hardware": "Matériel",
    "pid": "PID et F",
    "rates": "Rates",
    "tpa": "TPA",
    "filters": "Filtres",
    "motors": "Moteurs",
    "logging": "Enregistrement",
}
STATES = {
    "same": "Identique",
    "changed": "Modifié",
    "missing": "Absent",
    "unsupported": "Non pris en charge",
    "invalid": "Invalide",
    "ambiguous": "Alias contradictoires",
    "source": "Source incompatible",
    "unit": "Unité incompatible",
    "family": "Firmwares incompatibles",
    "rates_type": "Modèle de rates différent ou inconnu",
    "disabled": "Désactivé",
    "zero": "Zéro",
    "present": "Renseigné",
}
UNITS = {
    "raw": "brut",
    "count": "nombre",
    "enum": "code",
    "bool": "booléen",
    "poles": "pôles",
    "deg/s": "°/s",
    "in": "pouces",
}
LABELS = {
    "board": "Carte du journal",
    "modes": "Modes observés",
    "firmware": "Firmware",
    "nominal_hz": "Cadence nominale",
    "measured_hz": "Cadence mesurée",
    "rpm.poles": "Pôles des analyses RPM",
    "hardware.board": "Carte confirmée",
    "hardware.poles": "Pôles confirmés",
    "hardware.props": "Hélices",
    "hardware.battery": "Batterie",
    "hardware.esc": "ESC",
    "hardware.motors": "Moteurs",
    "hardware.mass_g": "Masse",
    "hardware.size_in": "Taille",
    "hardware.kv_rpm_per_v": "KV",
}


def title(f):
    return f"{f.log.get('file') or f.key[0][:10]} · {f.log.get('index') or '@' + str(f.key[1])} · {f.log.get('craft') or 'Nom inconnu'} · {f.key[0][:8]}"


def display(v):
    if v.state == "disabled":
        return "Désactivé (0)"
    return (
        str(v.value).replace("chirp_requested", "CHIRP demandé")
        if v.value is not None
        else STATES[v.state]
    )


def signed(x):
    return "—" if x is None else f"{x:+.6g}" if x else "0"


class ConfigurationDialog(QDialog):
    def __init__(self, parent, flights, active):
        super().__init__(parent)
        self.setWindowTitle("Comparaison des réglages · A et B")
        self.resize(1120, 710)
        self.flights = flights
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.a, self.b = QComboBox(), QComboBox()
        for name, box in (("Référence A", self.a), ("Vol B", self.b)):
            top.addWidget(QLabel(name))
            box.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            box.addItems([title(f) for f in flights])
            top.addWidget(box, 1)
        self.swap = QPushButton("Inverser A/B")
        self.swap.clicked.connect(self.invert)
        top.addWidget(self.swap)
        self.warning = label()
        layout.addWidget(self.warning)
        self.summary = label()
        layout.addWidget(self.summary)
        filters = QHBoxLayout()
        layout.addLayout(filters)
        self.group = QComboBox()
        self.group.addItem("Toutes les familles")
        for key, text in GROUPS.items():
            self.group.addItem(text, key)
        self.mode = QComboBox()
        self.mode.addItems(
            ["Modifiés", "Tous les champs", "Non comparables", "Identiques"]
        )
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher un réglage ou son alias")
        filters.addWidget(self.group)
        filters.addWidget(self.mode)
        filters.addWidget(self.search, 1)
        self.grid = table(
            [
                "Famille",
                "Paramètre",
                "A",
                "B",
                "Unité",
                "B − A",
                "Écart relatif",
                "État",
            ]
        )
        for column, width in ((0, 130), (1, 230), (4, 84), (5, 85), (6, 108), (7, 175)):
            self.grid.horizontalHeader().setSectionResizeMode(
                column, QHeaderView.ResizeMode.Interactive
            )
            self.grid.setColumnWidth(column, width)
        layout.addWidget(self.grid, 1)
        self.detail = label()
        layout.addWidget(self.detail)
        self.grid.currentCellChanged.connect(self.select)
        self.group.currentIndexChanged.connect(self.filter)
        self.mode.currentIndexChanged.connect(self.filter)
        self.search.textChanged.connect(self.filter)
        self.a.setCurrentIndex(flights.index(active))
        self.b.setCurrentIndex(int(self.a.currentIndex() == 0))
        for box in (self.a, self.b):
            box.currentIndexChanged.connect(self.update_pair)
        self.update_pair()

    def invert(self):
        i, j = self.a.currentIndex(), self.b.currentIndex()
        with QSignalBlocker(self.a), QSignalBlocker(self.b):
            self.a.setCurrentIndex(j)
            self.b.setCurrentIndex(i)
        self.update_pair()

    def update_pair(self):
        a, b = (self.flights[box.currentIndex()] for box in (self.a, self.b))
        for box in (self.a, self.b):
            box.setToolTip(box.currentText())
        self.rows = []
        self.summary.clear()
        self.summary.setToolTip("")
        if a.key == b.key:
            self.warning.setText("Même session · choisir un autre vol.")
            self.filter()
            return
        if not a.uid or not b.uid:
            note = "Identité non confirmée"
        elif a.uid != b.uid:
            note = "Drones distincts"
        else:
            note = "Même profil confirmé"
        self.warning.setText(
            note
            + " · Comparaison descriptive des valeurs enregistrées. Les écarts ne prouvent pas l’effet d’un réglage."
        )
        self.rows = list(compare(a, b))
        changed = sum(r.status == "changed" for r in self.rows)
        same = sum(r.status == "same" for r in self.rows)
        changes = sum(
            r.status == "changed" and r.group not in ("session", "hardware")
            for r in self.rows
        )
        self.summary.setText(
            f"{changed} écarts dont {changes} réglages   ·   {same} identiques   ·   {len(self.rows) - changed - same} non comparables   ·   Les écarts de pourcentage sont en points."
        )
        self.summary.setToolTip(
            "Empreintes des réglages comparables uniquement\n"
            + "\n".join(x or "Aucun" for x in fingerprints(self.rows))
        )
        self.filter()

    def filter(self):
        text = self.search.text().strip().casefold()
        mode = self.mode.currentIndex()
        self.grid.setRowCount(0)
        self.visible_rows = []
        lines = []
        for r in self.rows:
            if self.group.currentData() and self.group.currentData() != r.group:
                continue
            if not (
                r.status == "changed",
                True,
                r.status not in ("changed", "same"),
                r.status == "same",
            )[mode]:
                continue
            key = LABELS.get(r.key, r.key)
            if text not in f"{key} {r.key} {r.a.source} {r.b.source}".casefold():
                continue
            self.visible_rows.append(r)
            lines.append(
                [
                    GROUPS[r.group],
                    key,
                    display(r.a),
                    display(r.b),
                    UNITS.get(r.unit, r.unit),
                    signed(r.delta),
                    signed(r.relative) + " %" if r.relative is not None else "—",
                    STATES[r.status],
                ]
            )
        fill(self.grid, lines)
        if lines:
            self.grid.selectRow(0)
        else:
            self.detail.setText("Aucun champ pour cette sélection.")

    def select(self, row, *_):
        if row < 0:
            return
        r = self.visible_rows[row]
        self.detail.setText(
            f"{r.key} · {STATES[r.status]}\n"
            + "\n".join(
                f"{side} · {v.source or '—'} · {v.raw or '—'} · {STATES[v.state]}"
                for side, v in (("A", r.a), ("B", r.b))
            )
        )
