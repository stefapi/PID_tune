"""Offline flight preparation from the selected setting or comparison."""

from dataclasses import dataclass

from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..blackbox.settings import AXES
from .advisor import RULE_NAMES
from .events import NAMES
from .gains import GUIDE
from .health import card
from .navigation import caption
from .welcome import paragraph


@dataclass(frozen=True)
class Plan:
    source: str
    decision: str
    before: str
    during: str
    after: str
    rule: str | None

    @property
    def steps(self):
        return (
            ("Avant le vol", self.before),
            ("Pendant le vol", self.during),
            ("Au retour", self.after),
        )

    def text(self):
        return "\n\n".join(
            (
                "PID Tune · Prochain vol",
                self.source,
                self.decision,
                *(f"{title}\n{body}" for title, body in self.steps),
            )
        )


def source_label(session, axis):
    return f"{session['file']} · Session {session['index']} · {NAMES[axis]}"


def gestures(axis, group=0, key="D"):
    if group == 1:
        action = "Retrouvez les mêmes plages de gaz et les mêmes régimes moteur. Conservez les voies gyro et les régimes moteur dans le journal si disponibles."
    elif key in ("tpa", "low_tpa", "gravity", "relax"):
        action = "Reproduisez les variations de gaz habituelles dans des conditions similaires. Notez les passages où le comportement change."
    elif key in ("idle", "motor_output_limit"):
        action = "Repérez plusieurs passages habituels à gaz bas. Conservez les mesures de régime moteur si elles sont disponibles."
    elif key in ("Feedforward", "rates", "radio"):
        action = f"Répétez des mouvements de manche similaires en {NAMES[axis].lower()}. Notez le ressenti au début du mouvement."
    elif key == "I":
        action = "Repérez les phases de commande stable et les éventuelles dérives sur cet axe."
    else:
        action = f"Enregistrez plusieurs arrêts de {NAMES[axis].lower()} à des vitesses et des niveaux de gaz comparables."
    return "Utilisez le même drone dans des conditions similaires. " + action


def setting_plan(session, axis, group, row, check):
    source = (
        f"{source_label(session, axis)}\n{row.label} · Valeur du journal {row.current}"
    )
    rule = check.partition("/")[0] if check else None
    if row.exploratory:
        decision = f"Confiance faible · {row.label} · {row.current} → {row.target}. Hypothèse non validée."
        before = (
            row.why
            + " "
            + row.tip
            + " Traitez les alertes avant tout essai. Sauvegardez le profil et ne changez qu’un paramètre."
        )
        after = f"Comparez les deux journaux avec Ctrl+O. Revenez à {row.current} si les oscillations, le bruit ou le suivi se dégradent."
        return Plan(
            source, decision, before, gestures(axis, group, row.key), after, rule
        )
    if row.target != "—":
        decision = f"Essai proposé pour {row.label} · {row.target}"
        before = row.why + " Notez la valeur initiale. Ne changez que ce réglage."
        if group == 0:
            rule = "gain." + row.key
    else:
        decision = "Conservez les réglages actuels."
        before = row.why + " Aucune cible chiffrée validée pour ce réglage."
    tip = GUIDE.get(row.key, row.tip) if group == 0 else row.tip
    after = "Importer les deux journaux ensemble avec Ctrl+O. " + tip
    return Plan(source, decision, before, gestures(axis, group, row.key), after, rule)


def comparison_plan(session, axis, result, other=None, changes=0):
    source = "Référence A · " + source_label(session, axis)
    before = "Conservez le journal A et notez les conditions du vol de référence."
    after = "Importez A et le nouveau journal ensemble avec Ctrl+O. Comparez les arrêts sur le même axe."
    if result and other:
        source += "\nEssai B · " + source_label(other, axis)
        pairs = "paire" if result.count == 1 else "paires"
        before = f"Comparaison sur {result.count} {pairs} d’arrêts. "
        before += (
            "Plusieurs réglages ont changé. Vérifiez les écarts avant d’interpréter le résultat."
            if changes > 1
            else "Vérifiez la configuration et les conditions du vol à répéter."
        )
        x, y = result.metrics[3]
        if x is not None and y is not None and y > x:
            after += " Vérifiez si la hausse du bruit du terme D se répète."
        else:
            after += " Contrôlez aussi l’erreur de suivi et le bruit du terme D."
    return Plan(
        source,
        "Répétez le vol sans autre changement."
        if result
        else "Gardez les réglages actuels pour établir une référence.",
        before,
        gestures(axis),
        after,
        "pid.stop",
    )


class FlightPlan(QDialog):
    OPEN_CHECKS = 2

    def __init__(self, host, plan, *, comparison=False, title=None):
        super().__init__(host)
        self.plan = plan
        self.setWindowTitle(
            title
            or (
                "Préparer un vol de contrôle"
                if comparison
                else "Préparer le prochain vol"
            )
        )
        self.resize(670, min(635, host.height() - 45))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 18, 22, 18)
        outer.setSpacing(12)
        outer.addWidget(caption(self.windowTitle(), "title"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll, 1)
        body = QWidget()
        scroll.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(12)
        layout.addWidget(paragraph(plan.source))
        decision = paragraph(plan.decision)
        decision.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:13px; color:#e4edfa; font-weight:600;"
        )
        layout.addWidget(decision)
        for i, (heading, description) in enumerate(plan.steps, 1):
            step = card(layout, f"{i}   {heading}", 0)
            step.setContentsMargins(16, 12, 16, 12)
            step.addWidget(paragraph(description))
        layout.addStretch()
        if plan.rule:
            name = RULE_NAMES.get(plan.rule, plan.rule.removeprefix("gain."))
            self.checks = QPushButton(f"Ouvrir les fiches · {name} →")
            self.checks.setObjectName("primary" if comparison else "learn")
            self.checks.clicked.connect(lambda: self.done(self.OPEN_CHECKS))
            outer.addWidget(self.checks)
        actions = QHBoxLayout()
        outer.addLayout(actions)
        self.copy = QPushButton("Copier le plan")
        self.copy.clicked.connect(self.copy_plan)
        actions.addWidget(self.copy)
        actions.addStretch()
        close = QPushButton("Fermer")
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        if not comparison:
            self.compare = QPushButton("Utiliser ce vol comme A →")
            self.compare.setObjectName("primary")
            self.compare.clicked.connect(self.accept)
            actions.addWidget(self.compare)

    def copy_plan(self):
        QApplication.clipboard().setText(self.plan.text())
        self.copy.setText("Plan copié ✓")


def show_plan(host, session, axis, plan, *, comparison=False):
    dialog = FlightPlan(host, plan, comparison=comparison)
    result = dialog.exec()
    dialog.deleteLater()
    if result == FlightPlan.OPEN_CHECKS and plan.rule:
        host.open_checks(session=session, axis=AXES.index(axis), rule=plan.rule)
    elif result == QDialog.DialogCode.Accepted and not comparison:
        host.before_after.from_settings(use_active=True)


def calibration_plan(book, scope, value, minimum, step, metric=None):
    """Describe only the observed B and the collection protocol, never a new target."""
    log = book.reference.log
    source = f"Référence · {log['file']} · Session {log['index']}\n{scope}"
    if value is not None:
        unit = " Hz" if book.key.endswith("_static_hz") else ""
        source += f" · B observée {value}{unit}"
    if step.alert or step.action == "influence":
        if step.alert:
            reason = (
                "Dégradation observée"
                if step.action == "inspect"
                else "Dégradation révélée par le retrait d’une paire"
            )
            reason += f" · {NAMES[step.alert.axis]} · {metric}."
        else:
            reason = "Le verdict dépend d’une paire de vols."
        return Plan(
            source,
            "Suspendez les essais de B. Vérifiez le bilan avant de poursuivre.",
            reason
            + " Comparez le matériel, les configurations et les conditions des vols concernés.",
            "Aucun nouvel essai de B à prévoir sur la base de ce bilan.",
            "Dans le bilan, examinez les écarts par mesure et l’influence des vols. Conservez les paires défavorables.",
            None,
        )
    if step.action == "complete":
        return Plan(
            source,
            "Collecte terminée pour cette valeur. Aucune cible automatique.",
            "Les trois étapes disposent chacune d’au moins deux paires. Conservez les réglages actuels.",
            "Aucun vol supplémentaire requis pour ce contrôle.",
            "Relisez les mesures et les écarts entre vols. Un verdict stable ne démontre pas à lui seul un bénéfice.",
            None,
        )
    stage = {
        "repeat": "Répétition A/A",
        "calibration": "Calibration A/B",
        "validation": "Validation A/B",
    }[step.action]
    protocol = (
        "Deux vols aux réglages de référence."
        if step.action == "repeat"
        else "A reprend les réglages de référence. Seul le paramètre étudié diffère sur B."
    )
    if step.action != "repeat":
        protocol += " Utilisez des journaux existants" + (
            " avec la même valeur B observée."
            if value is not None
            else " avec un changement isolé."
        )
    a, b, c = step.missing
    scope_axes = (
        "sur chacun des trois axes"
        if len(book.axes) == 3
        else f"en {NAMES[book.axes[0]].lower()}"
    )
    return Plan(
        source,
        f"{stage} · Deux fichiers distincts, hors référence et essais précédents. Ce bilan ne prescrit aucun changement.",
        protocol
        + f" Pour atteindre deux paires par étape, il reste {2 * sum(step.missing)} fichiers distincts à réunir.\nPaires manquantes · A/A {a} · Calibration {b} · Validation {c}",
        f"Recherchez au moins {minimum} arrêt{'s' if minimum > 1 else ''} apparié{'s' if minimum > 1 else ''} {scope_axes}, à vitesses et niveaux de gaz comparables. Gardez le même matériel et des conditions similaires.",
        f"Avec Ctrl+O, ouvrez la référence et les deux fichiers du même profil. Sélectionnez la session de référence puis Réglages → Calibration personnelle → {stage}.",
        None,
    )
