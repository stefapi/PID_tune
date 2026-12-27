"""Flight selector and offline, page-specific guidance for the four guided views."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .navigation import caption, flight_actions, icon


class FlightHeader(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(12)
        self.picker = QPushButton(icon("drone", "#77afff", 24), "")
        self.picker.setIconSize(QSize(24, 24))
        self.picker.setObjectName("dronePicker")
        self.picker.setAccessibleName("Choisir un drone ou un vol")
        self.picker.setMenu(QMenu(self.picker))
        self.picker.menu().aboutToShow.connect(self.populate)
        line.addWidget(self.picker)
        self.firmware = caption("", "muted")
        self.firmware.setTextFormat(Qt.TextFormat.PlainText)
        line.addWidget(self.firmware)
        self.file = caption("", "muted")
        self.file.setTextFormat(Qt.TextFormat.PlainText)
        self.file.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        line.addWidget(self.file, 1)
        self.label = ""
        self.filename = ""

    def populate(self):
        menu = self.picker.menu()
        menu.clear()
        if self.host.entries:
            menu.addSection("Vol actif · choisir une session")
            flight_actions(self.host, menu)
            menu.addSeparator()
        menu.addAction(icon("drone"), "Gérer mes drones…", self.host.drones.click)
        menu.addAction(icon("plus"), "Importer un vol…", self.host.open_button.click)

    def refresh(self):
        w = self.host
        s = w.explorer.session
        profile = w.dashboard.hardware if s else None
        self.label = (
            profile.name
            if profile
            else s.get("craft") or ("Drone inconnu" if s else "PID Tune")
        )
        if profile and profile.size_in:
            self.label += f" {profile.size_in:g}″".replace(".", ",")
        self.picker.setEnabled(w.open_button.isEnabled())
        fw = s.get("firmware") or ""
        self.firmware.setText(" ".join(fw.split()[:2])[:32])
        self.firmware.setToolTip(fw)
        self.firmware.setVisible(bool(fw))
        self.filename = (
            f"{s['file']} · Session {s['index']}"
            if s
            else w.sessions.currentItem().text().splitlines()[0]
            if w.sessions.currentItem()
            else "Blackbox"
        )
        identity = (
            "Profil confirmé"
            if profile
            else "Nom du journal · profil non confirmé"
            if s
            else ""
        )
        self.picker.setToolTip(
            "\n".join(filter(None, [self.label, identity, self.filename, fw]))
        )
        self.file.setToolTip(self.filename)
        self.fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def fit(self):
        width = max(65, min(255, self.width() // 3))
        text = self.picker.fontMetrics().elidedText(
            self.label, Qt.TextElideMode.ElideRight, width
        )
        self.picker.setText(text.replace("&", "&&"))
        available = self.width() - self.picker.sizeHint().width() - 24
        if not self.firmware.isHidden():
            available -= self.firmware.sizeHint().width()
        metrics = self.file.fontMetrics()
        text = self.filename
        if metrics.horizontalAdvance(text) > available and self.host.explorer.session:
            session = self.host.explorer.session
            text = f"{session['file']} · S{session['index']}"
        self.file.setText(
            metrics.elidedText(text, Qt.TextElideMode.ElideMiddle, max(0, available))
        )


class GuidedHelp(QDialog):
    def __init__(self, w):
        super().__init__(w)
        self.setWindowTitle("Guide du pilote · Mode guidé")
        self.setFixedWidth(490)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)
        layout.addWidget(caption("PARCOURS GUIDÉ", "step"))
        page = w.tabs.currentWidget()
        active = bool(w.explorer.session)
        if active and page in w.sidebar.links:
            title = w.sidebar.links[page].accessibleName()
            intro, action, slot = {
                w.summary: (
                    "Lisez d’abord le bilan et la qualité du journal. Un point à examiner indique une vérification à faire avant de modifier les réglages.",
                    "Voir le diagnostic",
                    lambda: w.tabs.setCurrentWidget(w.diagnostics),
                ),
                w.diagnostics: (
                    "Choisissez un contrôle et un axe. Comparez les passages signalés aux autres gestes. Voir les preuves ouvre les mesures détaillées.",
                    "Voir les réglages concernés",
                    w.guided_advisor.settings,
                ),
                w.settings: (
                    "Sélectionnez une ligne pour lire son rôle. Actuel vient du journal. Un tiret dans Cible signifie qu’aucun essai chiffré n’est validé. Consultez les contrôles prioritaires avant tout changement.",
                    "Comparer sur cet axe",
                    w.before_after.from_settings,
                ),
                w.before_after: (
                    "Importez les deux vols ensemble. Choisissez A comme référence et B comme essai, puis vérifiez le drone et l’axe. Les écarts sur des gestes comparables ne démontrent pas la cause du changement.",
                    "Préparer un vol de contrôle",
                    w.before_after.prepare,
                ),
            }[page]
        else:
            title = "Ouvrir un journal Blackbox"
            intro = "Déposez un fichier BBL ou BFL dans la fenêtre. Si un fichier ne peut pas être lu, choisissez une autre session dans Mes vols ou importez un autre journal."
            action, slot = "Importer un vol", w.open_button.click
        self.title = caption(title, "cardTitle")
        layout.addWidget(self.title)
        for text in (
            intro,
            "Le sélecteur en haut à gauche change de vol. Le mode expert donne accès aux courbes, aux spectres et aux événements.",
        ):
            label = caption(text, "welcomeText")
            label.setWordWrap(True)
            layout.addWidget(label)
        self.action = QPushButton(action + " →")
        self.action.setObjectName("primary")
        self.action.setEnabled(w.open_button.isEnabled())
        self.action.clicked.connect(self.accept)
        self.action.clicked.connect(slot)
        layout.addWidget(self.action)
        examples = QPushButton("Guide complet et exemples · F2")
        examples.clicked.connect(self.accept)
        examples.clicked.connect(w.open_guide)
        layout.addWidget(examples)
