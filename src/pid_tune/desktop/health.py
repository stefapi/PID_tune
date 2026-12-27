"""Guided overview. All links resolve against the active dashboard generation."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..analysis.health import AXIS, GROUPS, PRIORITIES, priority, summary
from .navigation import caption, icon
from .welcome import drone_image, paragraph


def badge(label, text, tone):
    label.setText(text)
    if label.property("tone") != tone:
        label.setProperty("tone", tone)
        label.style().unpolish(label)
        label.style().polish(label)


def card(parent, title, stretch):
    frame = QFrame()
    frame.setObjectName("stepCard")
    parent.addWidget(frame, stretch)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(22, 18, 22, 18)
    layout.setSpacing(6)
    layout.addWidget(caption(title, "cardTitle"))
    return layout


class Entry(QPushButton):
    def __init__(self, title, symbol):
        super().__init__()
        self.setObjectName("healthEntry")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(64)
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 9, 4, 9)
        row.setSpacing(12)
        self.symbol = symbol
        self.image = caption("", "healthIcon")
        row.addWidget(self.image, 0, Qt.AlignmentFlag.AlignVCenter)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(caption(title, "entryTitle"))
        self.detail = caption("", "muted")
        self.detail.setWordWrap(True)
        self.detail.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        text.addWidget(self.detail)
        text.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        row.addLayout(text, 1)
        self.tag = caption("", "healthTag")
        row.addWidget(self.tag, 0, Qt.AlignmentFlag.AlignVCenter)
        self.title = title
        self.describe("", "›", "blue")

    def sizeHint(self):
        return self.layout().sizeHint()

    def minimumSizeHint(self):
        return self.layout().minimumSize()

    def describe(self, detail, state, tone):
        self.detail.setText(detail)
        badge(self.tag, state, tone)
        badge(self.image, "", tone)
        color = {
            "blue": "#8fbeff",
            "good": "#4cdeba",
            "warn": "#ffc174",
            "neutral": "#a1afc5",
        }[tone]
        self.image.setPixmap(icon(self.symbol, color).pixmap(20, 20))
        self.setAccessibleName(f"{self.title} · {detail} · {state}")


class HealthView(QScrollArea):
    def __init__(self, dashboard):
        super().__init__()
        self.panel = dashboard
        self.host = dashboard.host
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        body = QWidget()
        self.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(18)
        hero = QFrame()
        hero.setObjectName("healthHero")
        layout.addWidget(hero)
        row = QHBoxLayout(hero)
        row.setContentsMargins(28, 20, 16, 20)
        copy = QVBoxLayout()
        copy.setSpacing(9)
        row.addLayout(copy, 6)
        self.kicker = caption("", "step")
        self.title = caption("", "title")
        self.title.setWordWrap(True)
        self.description = paragraph("")
        for text in (self.kicker, self.title, self.description):
            copy.addWidget(text)
        self.action = QPushButton()
        self.action.setObjectName("primary")
        self.action.clicked.connect(self.follow)
        copy.addWidget(self.action, 0, Qt.AlignmentFlag.AlignLeft)
        row.addWidget(drone_image(), 4)
        self.columns = QHBoxLayout()
        self.columns.setSpacing(18)
        layout.addLayout(self.columns, 1)
        left = card(self.columns, "Bilan du vol", 4)
        self.rows = []
        self.entries = []
        for i, ((title, _), symbol) in enumerate(
            zip(GROUPS, ("undo", "target", "wave", "bar", "tune"), strict=True)
        ):
            button = Entry(title, symbol)
            button.clicked.connect(
                lambda checked=False, index=i: self.inspect(self.rows[index].target)
            )
            left.addWidget(button, 1)
            self.entries.append(button)
        right = card(self.columns, "Votre parcours", 3)
        self.steps = []
        for i, (name, detail, symbol) in enumerate(
            (
                ("Vérifier les données", "Qualité et durée du journal", "file"),
                (
                    "Comprendre le diagnostic",
                    "Examiner les phénomènes détectés",
                    "pulse",
                ),
                (
                    "Examiner les réglages",
                    "Retrouver les paramètres Betaflight",
                    "tune",
                ),
                ("Comparer deux vols", "Mesurer ce qui a changé", "swap"),
            )
        ):
            button = Entry(name, symbol)
            button.describe(detail, "›", "blue")
            button.clicked.connect(lambda checked=False, index=i: self.navigate(index))
            right.addWidget(button, 1)
            self.steps.append(button)
        self.help = QPushButton(icon("book"), "Comment lire ce bilan ?")
        self.help.setObjectName("learn")
        self.help.clicked.connect(self.explain)
        right.addWidget(self.help, 0, Qt.AlignmentFlag.AlignLeft)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.columns.setDirection(
            QHBoxLayout.Direction.TopToBottom
            if event.size().width() < 865
            else QHBoxLayout.Direction.LeftToRight
        )

    def explain(self):
        QMessageBox.information(
            self,
            "Lire le bilan",
            "Le bilan couvre les passages en mode Acro libre hors CHIRP. Les contrôles sont expérimentaux.\n\n"
            "À examiner · une mesure mérite une vérification.\nÀ revoir ensuite · un autre contrôle passe avant ce réglage.\n"
            "Mesuré · le chiffre décrit le vol, sans verdict. L’écart RMS résume la différence entre commande et mouvement.\n"
            "Sans écart · les contrôles de cette ligne n’ont rien signalé sur les trois axes.\n"
            "Partiel ou non évalué · certaines preuves manquent ou sont masquées.\n\n"
            "Cliquez sur une ligne pour voir les mesures disponibles. Aucune valeur n’est appliquée au drone.",
        )

    def navigate(self, index):
        w = self.host
        if index == 0:
            s = w.explorer.session
            QMessageBox.information(
                self,
                "Données du vol",
                f"{s['file']} · Session {s['index']}\n{w.stats[0].text()} · {w.stats[1].text()} · {s['frames']} trames\n"
                f"{w.coverage.text()}\n\n{w.notes.text() or 'Aucun avertissement de décodage.'}\n\n"
                "La qualité du journal et le comportement du drone sont évalués séparément.",
            )
        elif index == 1 and "diagnostics" in self.panel.results:
            self.panel.open_diagnostics()
        else:
            w.tabs.setCurrentWidget(
                (w.summary, w.diagnostics, w.settings, w.before_after)[index]
            )

    def inspect(self, target):
        if isinstance(target, tuple):
            self.panel.open(*target)
        elif target:
            self.host.guided_check(target)
        else:
            self.navigate(0)

    def follow(self):
        if self.first:
            self.inspect(self.first)
        elif not self.panel.run.isEnabled():
            self.host.open_button.click()
        elif "advisor" not in self.panel.results:
            self.panel.run.click()
        else:
            self.navigate(1)

    def sync_actions(self):
        busy = self.host.diagnostics.worker is not None
        self.action.setEnabled(not busy and self.host.worker is None)
        for button, row in zip(self.entries, self.rows, strict=False):
            button.setEnabled(not busy or not isinstance(row.target, str))

    def refresh(self):
        d = self.panel
        data = d.results
        session = self.host.explorer.session
        waiting = d.pending or bool(d.worker and d.generation == d.worker.generation)
        self.rows = summary(data, d.checks, waiting)
        for button, row in zip(self.entries, self.rows, strict=True):
            button.describe(row.detail, row.status, row.tone)
            button.setToolTip(
                "Voir les mesures" if row.target else "Voir les données du vol"
            )
        self.first = priority(d.checks) if not waiting else None
        if self.first:
            rule, axis = self.first.split("/")
            title, detail = PRIORITIES[rule]
            count = sum(v in ("recommended", "confirm") for v in d.checks.values())
            label = f"{count} contrôle{'s' if count > 1 else ''} à examiner · priorité au {AXIS[axis]}"
            action = "Examiner ce contrôle →"
        elif not d.run.isEnabled():
            label, title, detail, action = (
                "Données insuffisantes",
                "Un autre vol est nécessaire",
                d.guidance(),
                "Choisir un autre vol",
            )
        elif waiting:
            label, title, detail, action = (
                "Analyse automatique",
                d.message,
                d.guidance(),
                "Annuler l’analyse",
            )
        elif "advisor" not in data:
            label, title, detail, action = (
                "Calcul interrompu",
                "Bilan incomplet",
                "Les mesures disponibles restent visibles. Relancez l’analyse pour obtenir le bilan complet.",
                "Relancer l’analyse",
            )
        elif "blocked" in d.checks.values():
            label, title, detail, action = (
                "Prérequis",
                "Des vérifications restent nécessaires",
                "Un contrôle préalable empêche de conclure. Examinez les mesures avant de changer les réglages.",
                "Voir le diagnostic →",
            )
        elif data["advisor"][0].get("plan", {}).get("all_clear") and len(
            d.checks
        ) == len(data["advisor"][0]["cards"]):
            label, title, detail, action = (
                "Analyse terminée",
                "Aucun écart sur les contrôles réalisés",
                "Ces observations concernent uniquement les gestes enregistrés sur ce vol.",
                "Voir le diagnostic →",
            )
        else:
            label, title, detail, action = (
                "Analyse terminée",
                "Le bilan reste partiel",
                "Les contrôles visibles ne permettent pas de conclure sur l’ensemble du vol. Consultez les mesures disponibles.",
                "Voir le diagnostic →",
            )
        self.kicker.setStyleSheet("color:#ffc174" if self.first else "")
        self.kicker.setText(label.upper())
        self.title.setText(title)
        self.description.setText(detail)
        self.action.setText(action)
        self.sync_actions()
        partial = session["status"] == "partial" or not d.run.isEnabled()
        self.steps[0].describe(
            "Journal avec réserves" if partial else "Journal décodé",
            "›",
            "warn" if partial else "good",
        )
