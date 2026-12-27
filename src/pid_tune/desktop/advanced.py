"""Advanced Advisor observations and isolated classic TPA simulation."""

from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..advisor.advanced import tpa_interval, tpa_model
from ..blackbox.settings import SETTINGS
from .events import NAMES
from .maneuvers import table
from .response import label
from .stop_response import fill

FAMILY = {
    "tpa": "TPA",
    "low_tpa": "Low TPA",
    "gravity": "Anti-Gravity",
    "relax": "I-Term Relax",
    "idle": "Dynamic Idle",
    "radio": "Radio et lissage",
}
STATUS = {
    "inspect": "À examiner",
    "disabled": "Désactivé",
    "missing_setting": "Réglage absent ou invalide",
    "invalid_setting": "Réglage incompatible",
    "missing_gas": "Gaz indisponibles",
    "missing_d": "D absent ou nul",
    "missing_regime": "Régimes ou D incomplets",
    "low_latch": "Activation incertaine",
    "missing_idle": "Vérifier eRPM, pôles et gaz",
    "missing_gesture": "Geste ou I manquant",
    "axis_excluded": "Axe exclu du mode",
    "missing_rc": "Variations RC insuffisantes",
    "smoothing_off": "Lissage désactivé",
    "missing_cutoffs": "Coupures non enregistrées",
    "unsupported_firmware": "Révision non prise en charge",
    "invalid_clock": "Horloge invalide",
    "no_free_flight": "Aucun segment Acro libre",
}
METRIC = {
    "below": "D RMS sous le seuil",
    "above": "D RMS au-dessus",
    "rise": "|ΔI| médian à la montée",
    "fall": "|ΔI| médian à la baisse",
    "attack": "|ΔI| médian en attaque",
    "rpm_p05": "P05 du moteur le plus lent",
    "below_idle": "Trames sous la cible",
    "rc_p95": "P95 entre changements RC",
    "error_rms": "Erreur RMS",
}
NOTES = {
    "tpa": "Comparer des gestes similaires de part et d’autre du seuil sur des intervalles d’au moins 100 ms. Le boost peut décaler les gaz enregistrés par rapport à l’entrée du TPA.",
    "low_tpa": "Si le mode permanent est coupé, le Low TPA peut déjà être inactif après le premier franchissement. Simulation conditionnelle sur la branche basse active.",
    "gravity": "Comparer la variation du terme I sur les montées et baisses de gaz complètes, à consigne comparable. Le gain enregistré ne prouve pas l’activation en vol.",
    "relax": "Comparer les attaques rapides à erreur similaire. Une variation de I ne suffit pas à isoler l’effet du relâchement.",
    "idle": "Gaz ≤ 5 % pendant au moins 50 ms, tous moteurs renseignés. Comparer les passages avant de conclure. Une brève baisse sous la cible ne démontre pas un décrochage.",
    "radio": "Les intervalles entre changements de commande dépendent du pilote et du lissage. Ils ne mesurent pas la cadence des paquets radio. Les coupures actives proviennent de l’en-tête.",
}


def setting(row):
    p = row["parameters"]
    if "threshold_percent" in row:
        rate = p["tpa_rate" if row["family"] == "tpa" else "tpa_low_rate"]
        return f"{rate} % · seuil {row['threshold_percent']:g} %"
    if "target_rpm" in row:
        return f"{row['target_rpm']} tr/min"
    if row["family"] == "radio":
        active = p.get("rc_smoothing_active_cutoffs_ff_sp_thr")
        if p["rc_smoothing"] == 1 and active:
            return f"Consigne {active['setpoint']} · gaz {active['throttle']} Hz"
    if row["family"] == "relax":
        modes = {0: "Arrêt", 1: "RP", 2: "RPY", 3: "RP incr.", 4: "RPY incr."}
        if p.get("iterm_relax_cutoff") and p["iterm_relax"] in modes:
            return f"{modes[p['iterm_relax']]} · {p['iterm_relax_cutoff']} Hz"
    v = next(iter(p.values()))
    return "—" if v is None else str(v)


def measure(m):
    unit = {"raw": "brut", "rpm": "tr/min", "deg/s": "°/s"}.get(m["unit"], m["unit"])
    return f"{METRIC[m['key']]} {m['value']:.4g} {unit}"


def parameters(row):
    result = []
    for key, v in row["parameters"].items():
        if isinstance(v, dict):
            axis = row["axis"]
            v = v[axis] if axis in v else " / ".join(f"{k} {n}" for k, n in v.items())
        unit = SETTINGS[key].unit
        suffix = " " + unit if unit not in ("raw", "enum", "bool", "count") else ""
        result.append(f"{key} = {v}{suffix}" if v is not None else f"{key} inconnu")
    return "  ·  ".join(result)


class AdvancedPanel(QWidget):
    def __init__(self, advisor):
        super().__init__()
        layout = QVBoxLayout(self)
        self.title = label()
        layout.addWidget(self.title)
        self.grid = table(["Fonction", "Axe", "Réglage", "Observations", "État"])
        header = self.grid.horizontalHeader()
        for index in (0, 1, 2, 4):
            header.setSectionResizeMode(index, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.grid, 1)
        self.grid.currentCellChanged.connect(self.choose)
        self.detail = label()
        layout.addWidget(self.detail)
        self.note = label()
        layout.addWidget(self.note)
        line = QHBoxLayout()
        layout.addLayout(line)
        self.proofs = QComboBox()
        line.addWidget(self.proofs, 1)
        self.open = QPushButton("Voir les trames")
        self.open.clicked.connect(lambda: advisor.jump(self.proofs.currentData()))
        line.addWidget(self.open)
        self.model = QWidget()
        layout.addWidget(self.model)
        stack = QVBoxLayout(self.model)
        stack.setContentsMargins(0, 0, 0, 0)
        line = QHBoxLayout()
        stack.addLayout(line)

        def control(name):
            line.addWidget(QLabel(name))
            box = QDoubleSpinBox()
            box.setAccessibleName(name)
            box.setRange(0, 100)
            box.setSuffix(" %")
            line.addWidget(box)
            box.valueChanged.connect(self.simulate)
            return box

        self.gas = control("Gaz théoriques")
        self.target = control("Atténuation souhaitée")
        self.tolerance = control("Tolérance ± en points")
        self.simulation = label()
        stack.addWidget(self.simulation)
        self.clear()

    def clear(self, message=""):
        self.grid.setRowCount(0)
        self.rows = []
        self.title.setText(message)
        self.choose(-1)

    def present(self, report, axis):
        self.clear()
        data = report["plan"]["advanced"]
        if data["reason"]:
            self.title.setText(STATUS[data["reason"]])
            return
        self.title.setText(
            "Mesures Acro libre · Sélectionner une ligne pour examiner les preuves. Aucun changement de réglage validé."
        )
        self.rows = [r for r in data["rows"] if not axis or r["axis"] in (axis, None)]
        lines = []
        for r in self.rows:
            lines.append(
                [
                    FAMILY[r["family"]],
                    NAMES.get(r["axis"], "Tous"),
                    setting(r),
                    " · ".join(map(measure, r["measures"])) or "—",
                    STATUS[r["reason"]],
                ]
            )
        fill(self.grid, lines)
        if lines:
            self.grid.selectRow(0)

    def choose(self, index, *_):
        self.row = None
        self.model.hide()
        self.simulation.clear()
        self.note.clear()
        self.detail.clear()
        self.proofs.clear()
        self.open.setEnabled(False)
        if index < 0:
            return
        row = self.rows[index]
        self.detail.setText(parameters(row))
        note = NOTES[row["family"]]
        if "threshold_percent" in row:
            mode = "P et D" if row["parameters"]["tpa_mode"] == 0 else "D"
            note = f"TPA sur {mode}. " + note
        if row.get("poles"):
            source = {"correction": "correction locale", "header": "journal"}.get(
                row["origin"], row["origin"]
            )
            note += f" Conversion avec {row['poles']} pôles ({source})."
        self.note.setText(note)
        for m in row["measures"]:
            self.proofs.addItem(f"{measure(m)} · n = {m['count']}", m["reference"])
        self.open.setEnabled(bool(row["measures"]))
        if row.get("model"):
            self.low = row["family"] == "low_tpa"
            values = row["parameters"]
            self.rate = values["tpa_low_rate" if self.low else "tpa_rate"]
            self.bp = values["tpa_low_breakpoint" if self.low else "tpa_breakpoint"]
            self.gas.setValue(
                row["threshold_percent"] / 2
                if self.low
                else (100 + row["threshold_percent"]) / 2
            )
            self.target.setValue(max(0, self.rate / 2))
            self.tolerance.setValue(0)
            self.row = row
            self.model.show()
            self.simulate()

    def simulate(self):
        if not self.row:
            return
        gas = self.gas.value()
        factor = tpa_model(self.rate, self.bp, gas, low=self.low)
        limits = tpa_interval(
            self.bp, gas, self.target.value(), self.tolerance.value(), low=self.low
        )
        msg = f"Simulation TPA classique · facteur de la branche actuelle ×{factor:.3f} · "
        if limits:
            a, b = limits
            msg += f"taux simulé {a}–{b} % (écart {a - self.rate:+} à {b - self.rate:+} points)"
        else:
            msg += "aucun taux identifiable pour ces gaz et cet objectif"
        self.simulation.setText(msg)
