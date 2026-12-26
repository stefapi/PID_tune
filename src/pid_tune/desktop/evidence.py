"""Read-only, source-linked measurements for future Advisor rules."""

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..analysis.tracking import Tracking
from .comparison import AXES, conditions
from .response import REASONS, label

METRICS = {
    "error_rms": "Erreur RMS",
    "term_rms": "RMS du terme",
    "rebound": "Rebond médian",
    "i_delta": "Médiane |Δ I|",
    "i_return": "Médiane |écart I à +100 ms|",
    "d_peak": "Médiane |pic D à l’arrêt|",
    "d_power": "Puissance D 100–400 Hz",
    "f_peak": "Médiane |pic F à l’attaque|",
    "attack_error": "Médiane |erreur moyenne à l’attaque|",
    "rc_median": "Intervalle médian entre variations RC",
    "rc_p95": "P95 des intervalles entre variations RC",
    "rssi_min": "RSSI minimal enregistré",
}
BASES = {
    "pairs": "paires",
    "intervals": "intervalles",
    "windows": "fenêtres",
    "stop": "arrêts",
    "attack": "attaques",
    "drift": "épisodes",
}
LIMITS = {
    "rc_not_packets": "Les intervalles dépendent des gestes et du lissage. Ils ne mesurent ni la cadence radio ni les pertes de paquets.",
    "rc_cuts": "Intervalles traversant une coupure ou une exclusion écartés.",
    "missing_rc": "Commande RC absente.",
    "invalid_rc": "Aucune paire RC valide.",
    "constant_rc": "Commande RC constante sur les paires retenues.",
    "few_changes": "Deux variations successives sur une plage continue sont nécessaires.",
    "missing_rssi": "RSSI absent.",
    "invalid_rssi": "RSSI indisponible sur les paires RC.",
    "missing_rxSignalReceived": "État de réception absent.",
    "missing_rxFlightChannelsValid": "Validité des canaux inconnue.",
    "term_absent": "Terme absent du log.",
    "term_zero": "Terme mesuré à zéro.",
    "term_invalid": "Terme sans paire valide.",
    "partial_term": "Couverture partielle du terme.",
    "partial_cases": "Certains cas sont incomplets ou rejetés.",
    "ff_disabled": "Poids F configuré à zéro.",
    "unknown_i_limit": "Limite I inconnue.",
    "filter_delay": "Les filtres peuvent retarder D. Le bruit et le rebond portent sur des fenêtres différentes.",
    "missing_parameter": "Réglage principal inconnu.",
    "no_primary": "Mesure principale indisponible.",
    "no_counterpart": "Contrepartie indisponible.",
}
STATES = {
    "missing": "absent",
    "unsupported": "non pris en charge",
    "ambiguous": "ambigu",
    "invalid": "invalide",
    "disabled": "désactivé",
}


class EvidenceDialog(QDialog):
    def __init__(self, parent, analysis: Tracking, session: dict):
        super().__init__(parent)
        self.analysis = analysis
        self.setWindowTitle("Mesures pour le Tuning Advisor")
        self.resize(930, 560)
        self.target: tuple[int, int, int] | None = None
        self.preset = 0
        layout = QVBoxLayout(self)
        header = label()
        header.setText(
            f"{session.get('file', '')} · session {session['index']} · {session.get('family', '')} · Acro libre\n{conditions(analysis)}"
        )
        layout.addWidget(header)
        controls = QHBoxLayout()
        self.axis = QComboBox()
        self.axis.addItems(AXES)
        self.family = QComboBox()
        self.family.addItems(
            [
                "P · suivi",
                "I · erreur persistante",
                "D · amortissement",
                "F · feedforward",
                "Radio · commandes",
            ]
        )
        controls.addWidget(self.axis)
        controls.addWidget(self.family, 1)
        layout.addLayout(controls)
        self.coverage = label()
        layout.addWidget(self.coverage)
        self.parameters = label()
        layout.addWidget(self.parameters)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["Rôle", "Mesure", "Valeur", "Retenus / candidats"]
        )
        self.table.verticalHeader().hide()
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        self.limits = label()
        layout.addWidget(self.limits)
        self.origin = label()
        layout.addWidget(self.origin)
        row = QHBoxLayout()
        row.addWidget(QLabel("Plage source"))
        self.range_number = QSpinBox()
        row.addWidget(self.range_number)
        self.frames = QLabel()
        row.addWidget(self.frames, 1)
        self.open_button = QPushButton("Ouvrir dans Courbes")
        row.addWidget(self.open_button)
        self.open_button.clicked.connect(self.jump)
        close = QPushButton("Fermer")
        close.clicked.connect(self.reject)
        row.addWidget(close)
        layout.addLayout(row)
        layout.addWidget(
            QLabel(
                "Observations descriptives · Les effectifs peuvent différer entre mesures. Aucun conseil de réglage."
            )
        )
        self.axis.currentIndexChanged.connect(self.refresh)
        self.family.currentIndexChanged.connect(self.refresh)
        self.table.currentCellChanged.connect(self.select)
        self.range_number.valueChanged.connect(self.update_frames)
        self.refresh()

    def refresh(self):
        axis = self.analysis.axes[self.axis.currentIndex()]
        self.table.setRowCount(0)
        self.parameters.clear()
        facts = axis.frequency_facts
        self.coverage.clear()
        self.coverage.setToolTip("")
        if facts:
            bands = [
                f"{a:.2f}–{b:.2f}" if a != b else f"{a:.2f}" for a, b in facts.bands
            ]
            self.coverage.setText(
                f"Welch · {facts.windows} fenêtres · bandes en Hz · "
                + (" / ".join(bands[:4]) or "aucune")
                + (" …" if len(bands) > 4 else "")
                + " · aucune préconisation de coupure"
            )
            self.coverage.setToolTip(
                "\n".join(
                    [
                        f"Résolution {facts.resolution_hz:.2f} Hz · seuil de puissance {facts.input_floor:.3g} (°/s)²/Hz · rejets horloge {facts.clock_rejections}",
                        *bands,
                        *(
                            f"{a:.2f}–{b:.2f} Hz · {REASONS.get(reason, reason)}"
                            for a, b, reason in facts.exclusions
                        ),
                    ]
                )
            )
        if not axis.evidence:
            self.limits.setText(
                "Suivi indisponible pour cet axe. Consulter le motif dans Suivi PID."
            )
            self.select(-1)
            return
        evidence = axis.evidence[self.family.currentIndex()]
        settings = []
        for p in evidence.parameters:
            unit = "" if p.unit == "raw" else " " + p.unit.replace("deg", "°")
            value = (
                f"{p.value}{unit}"
                if p.value is not None
                else STATES.get(p.state, p.state)
            )
            settings.append(f"{p.key} = {value}")
        self.parameters.setText("   ·   ".join(settings))
        self.limits.setText(" ".join(LIMITS[k] for k in evidence.limits))
        self.measures = (evidence.primary, evidence.counterpart, *evidence.context)
        self.table.setRowCount(len(self.measures))
        for i, m in enumerate(self.measures):
            values = [
                "Mesure" if i == 0 else "Contrepartie" if i == 1 else "Contexte",
                METRICS[m.key],
                "—"
                if m.value is None
                else f"{m.value:.5g} {m.unit.replace('deg', '°').replace('raw', 'brut')}",
                f"{m.count} / {m.eligible} {BASES[m.basis]}",
            ]
            for j, text in enumerate(values):
                self.table.setItem(i, j, QTableWidgetItem(text))
        self.table.resizeColumnsToContents()
        self.table.setCurrentCell(0, 0)

    def select(self, row):
        self.measure = self.measures[row] if row >= 0 else None
        m = self.measure
        n = len(m.ranges) if m else 0
        self.range_number.setEnabled(bool(n))
        self.open_button.setEnabled(bool(n))
        self.range_number.setRange(int(n > 0), n)
        self.range_number.setValue(
            m.nearest + 1 if m and m.nearest is not None else int(n > 0)
        )
        self.range_number.setSuffix(f" / {n}")
        if m:
            axis = self.analysis.axes[self.axis.currentIndex()]
            evidence = axis.evidence[self.family.currentIndex()]
            self.origin.setText(
                f"{evidence.method} · {axis.axis}.{evidence.target}.{m.key} · {', '.join(m.fields)}"
            )
        else:
            self.origin.clear()
        self.update_frames()

    def update_frames(self):
        self.frames.clear()
        if self.range_number.value() and self.measure:
            first, stop = self.measure.ranges[self.range_number.value() - 1]
            suffix = (
                " · valeur la plus proche"
                if self.measure.nearest == self.range_number.value() - 1
                else ""
            )
            self.frames.setText(f"Trames {first} à {stop - 1}{suffix}")

    def jump(self):
        if self.measure and self.range_number.value():
            first, stop = self.measure.ranges[self.range_number.value() - 1]
            self.target = self.axis.currentIndex(), int(first), int(stop)
            key = self.measure.key
            if key in ("rc_median", "rc_p95", "rssi_min"):
                self.preset = 4
            elif key == "d_power":
                self.preset = 3
            elif key in ("i_delta", "i_return", "f_peak", "d_peak", "term_rms"):
                self.preset = 1
            self.accept()
