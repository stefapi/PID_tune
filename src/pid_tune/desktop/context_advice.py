"""Read-only links from exploratory measurements to existing Advisor decisions."""

from dataclasses import dataclass

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton

from .before_after import number
from .navigation import caption
from .setting_rows import GAINS, advanced, filters, gains


@dataclass(frozen=True)
class Evidence:
    axis: str
    summary: str
    follow_up: str
    settings: tuple[tuple[int, str], ...]


def throttle_evidence(axis, episode, title):
    if episode.status not in ("transient", "persistent", "background"):
        return None
    summary = f"Propwash · {number(episode.seconds)} s · {title} · Gyro 20–90 Hz de {number(episode.gyro[0])} à {number(episode.gyro[1])} (°/s)²."
    if episode.status == "transient":
        return Evidence(
            axis,
            summary,
            "Comparez plusieurs variations de gaz à consigne stable. Vérifiez le bruit du terme D avant tout essai. La cause reste incertaine.",
            ((0, "D"), (1, "dterm_lpf1"), (2, "gravity")),
        )
    return Evidence(
        axis,
        summary,
        "Vérifiez les hélices et les fixations, puis comparez les pics aux régimes moteur à gaz constants. Cette mesure ne détermine aucune coupure.",
        ((1, "rpm"), (1, "gyro_lpf2"), (1, "dyn_notch")),
    )


def direction_evidence(axis, data):
    if not data.result:
        return None
    count = data.result.count
    diff = data.differences()[0]
    summary = f"Asymétries · {count} {'paire' if count == 1 else 'paires'} · Écart médian de rebond (sens positif moins sens négatif) de {number(diff)} points."
    tip = "Répétez les arrêts dans les deux sens et vérifiez les hélices et les moteurs. Un gain commun à l’axe ne cible pas un seul sens."
    if count < 5:
        tip = "Peu de paires disponibles. " + tip
    return Evidence(axis, summary, tip, ((0, "D"), (0, "P"), (2, "motor_output_limit")))


def trend_evidence(axis, setting, paired, active):
    stats = paired[active]
    if not stats.count:
        return None
    others = [s.metrics[0] for k, s in paired.items() if k != active]
    reference = (
        f"{number(others[0])} % sur l’autre vol"
        if len(others) == 1
        else f"de {number(min(others))} à {number(max(others))} % sur les autres vols"
    )
    gestures = "1 geste commun" if stats.count == 1 else f"{stats.count} gestes communs"
    summary = f"Tendances · {len(paired)} vols · {gestures} par vol · Rebond médian du vol actif {number(stats.metrics[0])} %, {reference}."
    tip = "Contrôlez les autres différences de configuration et comparez le suivi au bruit D avant d’attribuer un effet à ce réglage."
    if stats.metrics[3] is None:
        tip = "Bruit D incomplet. Vérifiez la présence du terme D dans les journaux avant de comparer l’amortissement."
    if stats.count < 5:
        tip = "Peu de gestes communs. " + tip
    return Evidence(axis, summary, tip, (setting,))


class AdviceBar(QHBoxLayout):
    def __init__(self, dialog, host, session):
        super().__init__()
        self.host = host
        self.session = session
        self.generation = host.dashboard.generation
        self.evidence = None
        self.label = caption("Tuning Advisor", "step")
        self.picker = QComboBox()
        self.picker.setAccessibleName("Réglage à examiner sur le vol actif")
        self.picker.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.open = QPushButton("Voir le réglage  →")
        self.open.setObjectName("primary")
        self.open.clicked.connect(dialog.accept)
        self.addWidget(self.label)
        self.addWidget(self.picker, 1)
        self.addWidget(self.open)
        self.addWidget(dialog.close_button)
        self.update_evidence(None)
        host.dashboard.updated.connect(self.refresh)

    def valid(self):
        return (
            self.host.explorer.session is self.session
            and self.host.dashboard.generation == self.generation
        )

    def update_evidence(self, evidence):
        self.evidence = evidence
        self.refresh()

    def refresh(self):
        e = self.evidence
        available = e is not None and self.valid()
        for widget in (self.label, self.picker, self.open):
            widget.setVisible(available)
        self.open.setEnabled(available)
        if not available:
            return
        plan = self.host.dashboard.results.get("advisor", ({},))[0].get("plan", {})
        selected = self.picker.currentData()
        with QSignalBlocker(self.picker):
            self.picker.clear()
            for group, key in e.settings:
                build = (gains, filters, advanced)[group]
                row = next(r for r in build(self.session, plan, e.axis) if r.key == key)
                decision = (
                    row.decision
                    if row.target == "—"
                    else f"{row.decision} · {row.target}"
                )
                label = f"{row.label} · {GAINS[key][0]}" if group == 0 else row.label
                self.picker.addItem(
                    f"{label}   ·   {row.current}   ·   {decision}", key
                )
                self.picker.setItemData(
                    self.picker.count() - 1, row.why, Qt.ItemDataRole.ToolTipRole
                )
            if (index := self.picker.findData(selected)) >= 0:
                self.picker.setCurrentIndex(index)

    def selection(self):
        if self.valid() and self.evidence and self.picker.currentIndex() >= 0:
            return self.evidence, self.evidence.settings[self.picker.currentIndex()]
