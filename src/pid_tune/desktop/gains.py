"""Show the same per-axis decisions as the offline JSON report."""

from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..advisor.gains import GUARDS, TARGET
from .events import NAMES
from .evidence import LIMITS, METRICS
from .maneuvers import table
from .response import label
from .stop_response import fill

REASONS = {
    "conflict": "Conflit de réglages",
    "unsupported_firmware": "Firmware hors périmètre",
    "invalid_clock": "Horloge invalide",
    "no_free_flight": "Acro libre absent",
    "unknown_gain": "Valeur inconnue",
    "inactive": "Valeur nulle",
    "blocked": "Contrôle prioritaire",
    "missing_term": "Terme ou geste incomplet",
    "missing_guard": "Mesures incomplètes",
    "no_calibration": "Calibration manquante",
    "outside_domain": "Plage non confirmée",
    "qualified": "Validé dans ce contexte",
}
METRIC_NAMES = {**METRICS, "margin_percent": "Marge moteur minimale aux arrêts"}
GUIDE = {
    "P": "Comparer l’erreur de suivi et les rebonds sur plusieurs arrêts similaires.",
    "I": "Relever plusieurs dérives à commande stable et le retour du terme I.",
    "D": "Comparer les rebonds à la puissance D et à la marge moteur sur les arrêts.",
    "D Max": "Vérifier l’activation du D dynamique. Le pic D seul ne permet pas de l’isoler.",
    "Feedforward": "Comparer les pics F et l’erreur en attaque sur des fronts de consigne similaires.",
}


def cells(row):
    values = [
        NAMES[row["axis"]],
        row["gain"],
        str(row["current"]) if row["current"] is not None else "—",
    ]
    p = row["proposal"]
    if not p and (h := row.get("hypothesis")):
        return [
            *values,
            "Baisse",
            "—",
            str(h["delta"]),
            str(h["value"]),
            "Confiance faible",
        ]
    if not p:
        return [*values, "—", "—", "—", "—", REASONS[row["reason"]]]

    def interval(low, high, fmt):
        return format(low, fmt) if low == high else f"{low:{fmt}} à {high:{fmt}}"

    return [
        *values,
        "Hausse" if p["direction"] == "increase" else "Baisse",
        interval(p["lower"], p["upper"], "d"),
        interval(p["delta_lower"], p["delta_upper"], "+d"),
        str(p["first_trial"]),
        REASONS[row["reason"]],
    ]


class GainsPanel(QWidget):
    def __init__(self, advisor):
        super().__init__()
        self.advisor = advisor
        layout = QVBoxLayout(self)
        self.title = label()
        layout.addWidget(self.title)
        self.grid = table(
            [
                "Axe",
                "Gain",
                "Actuel",
                "Sens",
                "Plage",
                "Variation",
                "1er essai",
                "Décision",
                "Mesure observée",
            ]
        )
        header = self.grid.horizontalHeader()
        for column in (7, 8):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.grid.currentCellChanged.connect(self.select)
        layout.addWidget(self.grid, 1)
        self.detail = label()
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.proofs = QComboBox()
        row.addWidget(self.proofs, 1)
        self.open = QPushButton("Voir les trames")
        self.open.clicked.connect(lambda: advisor.jump(self.proofs.currentData()))
        row.addWidget(self.open)
        self.check = QPushButton("Voir le contrôle")
        self.check.clicked.connect(lambda: advisor.follow(self.control))
        row.addWidget(self.check)
        self.verify = QPushButton("Figer la plage A/B…")
        self.verify.clicked.connect(self.freeze)
        row.addWidget(self.verify)
        self.clear()

    def freeze(self):
        row = self.rows[self.grid.currentRow()]
        self.advisor.verify_rule(row["axis"], "gain." + row["gain"])

    def clear(self):
        self.verify.setEnabled(False)
        self.grid.setRowCount(0)
        self.title.clear()
        self.detail.clear()
        self.proofs.clear()
        self.open.setEnabled(False)
        self.check.setEnabled(False)

    def present(self, report, axis):
        self.clear()
        self.rows = [
            row
            for row in report["plan"]["gains"]["rows"]
            if not axis or row["axis"] == axis
        ]
        self.context = report["context"]
        count = sum(bool(r["proposal"]) for r in self.rows)
        low = sum("hypothesis" in r for r in self.rows)
        self.title.setText(
            f"{count} proposition(s) validée(s) · {low} hypothèse(s) de confiance faible. Vérifiez les alertes avant tout essai."
            if low
            else f"{count} proposition(s) · Tester un seul changement à la fois."
            if count
            else "Aucune plage validée · Sélectionnez un gain pour examiner les mesures et les prérequis."
        )
        lines = []
        for row in self.rows:
            data = (
                self.context.get(row["axis"], {}).get("gains", {}).get("readings", {})
            )
            key = row["target"]
            measure = data.get(key)
            text = "—"
            if measure:
                text = f"{METRIC_NAMES[key]} · {measure['value']:.3g} {measure['unit']}"
            lines.append([*cells(row), text])
        fill(self.grid, lines)
        self.grid.selectRow(
            next((i for i, r in enumerate(self.rows) if r["proposal"]), 0)
        )

    def select(self, index, *_):
        if index < 0:
            return
        row = self.rows[index]
        self.verify.setEnabled(
            bool(row["proposal"]) and self.advisor.selection.currentData() is None
        )
        gain, axis = row["gain"], row["axis"]
        data = self.context.get(axis, {}).get("gains", {}).get("readings", {})
        self.proofs.clear()
        metrics = dict.fromkeys((TARGET[gain], *GUARDS, *data))
        for key in metrics:
            if key in data:
                m = data[key]
                self.proofs.addItem(
                    f"{METRIC_NAMES[key]} · {m['value']:.3g} {m['unit']} · {m['count']}/{m['eligible']}",
                    m["reference"],
                )
        self.open.setEnabled(bool(data))
        details = [row["parameter"], REASONS[row["reason"]], GUIDE[gain]]
        if h := row.get("hypothesis"):
            details.append(
                f"Confiance faible · {h['current']} → {h['value']} ({h['delta']:+d}). Hypothèse non validée, à examiner après les contrôles prioritaires."
            )
        self.control = next(
            (k for k in row["blocked_by"] if k in self.advisor.by_id), None
        )
        self.check.setEnabled(bool(self.control))
        if self.control:
            details.append(self.advisor.describe(self.control))
        elif row["blocked_by"]:
            details.append("Examiner le pic mécanique de cet axe.")
        elif row["reason"] == "missing_guard":
            details.append(
                "À compléter · "
                + ", ".join(
                    METRIC_NAMES[k]
                    for k in (TARGET[gain], *GUARDS)
                    if k not in data or data[k]["count"] != data[k]["eligible"]
                )
            )
        elif row["reason"] == "missing_term":
            details.extend(LIMITS[k] for k in row["limits"] if k in LIMITS)
        elif row["reason"] == "no_calibration":
            details.append("Il manque des vols comparables où seul ce gain varie.")
        elif p := row["proposal"]:
            details.append(
                f"Effet minimal étudié · baisse de {p['minimum_effect']:g} {data[p['target']]['unit']} sur {METRIC_NAMES[p['target']]} · {len(p['evidence'])} paires A/B."
            )
            details.append(
                f"Calibration {p['calibration']} · contrôler {METRIC_NAMES[p['target']]} et revenir à {p['current']} si un indicateur secondaire se dégrade."
            )
        if row["calibration"] is None and row["reason"] in (
            "blocked",
            "missing_guard",
            "missing_term",
        ):
            details.append(
                "Aucune calibration indépendante disponible pour ce réglage."
            )
        self.detail.setText(" · ".join(details))
