"""Inspect measured PID terms and open the exact native samples behind a row."""

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..analysis.contributions import Span
from ..analysis.tracking import Tracking

STATES = {
    "zero": "Nul mesuré",
    "active": "Actif",
    "invalid": "Sans paire valide",
    "absent": "Absent",
}
KINDS = {
    "attack": "Attaques",
    "stop": "Arrêts",
    "drift": "Erreurs persistantes",
    "coupling": "Couplage",
}


def number(x):
    return "—" if x is None else f"{x:.2f}"


class ContributionsDialog(QDialog):
    def __init__(self, parent, analysis: Tracking, labels: dict[str, str]):
        super().__init__(parent)
        self.analysis = analysis
        self.labels = labels
        self.target: tuple[int, int, int] | None = None
        self.spans: list[Span] = []
        self.setWindowTitle("Contributions PID et couplage")
        self.resize(930, 640)
        layout = QVBoxLayout(self)
        self.axis = QComboBox()
        self.axis.addItems([labels[a.axis] for a in analysis.axes])
        layout.addWidget(self.axis)
        self.terms = self.table()
        self.terms.setFixedHeight(165)
        layout.addWidget(self.terms)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.kind = QComboBox()
        self.kind.addItems(list(KINDS.values()))
        layout.addWidget(self.kind)
        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.events = self.table()
        layout.addWidget(self.events, 1)
        buttons = QHBoxLayout()
        self.open_button = QPushButton("Ouvrir la plage dans Courbes")
        self.open_button.clicked.connect(self.jump)
        buttons.addWidget(self.open_button)
        close = QPushButton("Fermer")
        close.clicked.connect(self.reject)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.events.cellDoubleClicked.connect(self.jump)
        self.axis.currentIndexChanged.connect(self.refresh)
        self.kind.currentIndexChanged.connect(self.refresh)
        self.refresh()

    @staticmethod
    def table():
        table = QTableWidget()
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.verticalHeader().hide()
        table.horizontalHeader().setStretchLastSection(True)
        return table

    @staticmethod
    def fill(table, headers, rows):
        table.setRowCount(len(rows))
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                table.setItem(i, j, QTableWidgetItem(value))
        table.resizeColumnsToContents()
        if rows:
            table.selectRow(0)

    def refresh(self):
        d = self.analysis.axes[self.axis.currentIndex()].contributions
        self.spans.clear()
        self.open_button.setEnabled(False)
        self.events.setRowCount(0)
        self.terms.setRowCount(0)
        self.note.clear()
        if d is None:
            self.summary.setText(
                "Suivi indisponible sur cet axe. Voir le motif dans Suivi PID."
            )
            return
        self.fill(
            self.terms,
            ["Terme", "Signal", "Durée (s)", "RMS brute", "Pic signé brut"],
            [
                [
                    t.name,
                    STATES[t.state],
                    f"{t.duration_us / 1e6:.4f}",
                    number(t.rms),
                    number(t.peak),
                ]
                for t in d.terms
            ],
        )
        ff = (
            "inconnu"
            if d.ff_weight is None
            else ("0 (désactivé)" if d.ff_weight == 0 else str(d.ff_weight))
        )
        limit = (
            "limite I inconnue"
            if not d.i_limit
            else f"≥ 95 % de ±{d.i_limit} pendant {number(d.near_limit_us / 1000 if d.near_limit_us is not None else None)} ms"
        )
        opposition = number(None if d.opposition is None else 100 * d.opposition)
        self.summary.setText(
            f"Poids F configuré · {ff}    |    I · {limit}\n"
            f"D opposé à l’accélération · {opposition} % du temps où le gyro varie    |    Puissance D 100–400 Hz · {number(d.band_power)} unités² ({d.windows} fenêtres)\n"
            "— mesure indisponible. Le filtrage peut décaler D. Ces associations ne démontrent aucun effet causal."
        )
        kind = list(KINDS)[self.kind.currentIndex()]
        headers = ["Début (s)", "Plage (ms)", "Trames incluses"]
        rows = []

        def add(span, *values):
            self.spans.append(span)
            rows.append(
                [
                    f"{span.start_us / 1e6:.6f}",
                    number(span.duration_us / 1000),
                    f"{span.first}–{span.stop - 1}",
                    *map(number, values),
                ]
            )

        if kind == "coupling":
            headers += [
                "Axe",
                "Consigne RMS",
                "Gyro principal",
                "Gyro secondaire",
                "Rapport (%)",
            ]
            note = (
                "Consigne ≥ 100 °/s pendant 50 ms, autres axes ≤ 20 %. RMS en °/s. Rapport masqué sous 50 °/s de gyro principal. "
                f"Commandes simultanées exclues · {d.simultaneous_us / 1e6:.3f} s."
            )
            if not d.isolation_available:
                note = (
                    "Les consignes et gyros qualifiés des trois axes sont nécessaires."
                )
            elif not d.transverse:
                note += " Aucun mouvement isolé exploitable."
            for t in d.transverse:
                add(
                    t.span,
                    t.command,
                    t.primary,
                    t.secondary,
                    None if t.ratio is None else t.ratio * 100,
                )
                rows[-1].insert(3, self.labels[t.axis])
        else:
            headers += ["Geste (ms)", "Δ consigne (°/s)", "Erreur moy. (°/s)"]
            gestures = [g for g in d.gestures if g.kind == kind]
            if kind == "attack":
                headers += ["Pic F brut"]
                active = sum(g.f_peak is not None and g.f_peak != 0 for g in gestures)
                zero = sum(g.f_peak == 0 for g in gestures)
                note = f"De ≤ 20 à ≥ 100 °/s en 60 ms maximum. F actif sur {active} attaques, nul sur {zero}, indisponible sur {len(gestures) - active - zero}."
                for g in gestures:
                    add(g.span, g.transition_us / 1000, g.delta, g.error_mean, g.f_peak)
            elif kind == "stop":
                headers += ["Pic D brut", "Rebond (°/s)"]
                note = "De ≥ 100 à ≤ 20 °/s en 60 ms maximum. Pic D et erreur sur la transition. Rebond inverse maximal pendant les 50 ms au neutre qui suivent."
                for g in gestures:
                    add(
                        g.span,
                        g.transition_us / 1000,
                        g.delta,
                        g.error_mean,
                        g.d_peak,
                        g.rebound,
                    )
            else:
                headers += ["Δ I brut", "Écart I à +100 ms"]
                note = "Erreur de même signe ≥ 5 °/s en valeur absolue pendant au moins 50 ms. Les deux écarts de I sont relatifs au début. La plage inclut les 100 ms de suivi si disponibles."
                for g in gestures:
                    add(
                        g.span,
                        g.transition_us / 1000,
                        g.delta,
                        g.error_mean,
                        g.i_delta,
                        g.i_residual,
                    )
        self.note.setText(f"{len(rows)} observations · {note}")
        self.fill(self.events, headers, rows)
        self.open_button.setEnabled(bool(rows))

    def jump(self):
        row = self.events.currentRow()
        if row >= 0:
            span = self.spans[row]
            self.target = self.axis.currentIndex(), span.first, span.stop
            self.accept()
