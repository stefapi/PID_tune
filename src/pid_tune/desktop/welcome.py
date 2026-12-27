"""First import and recovery actions for the native desktop."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .guide import EXAMPLES, example_folder
from .navigation import caption, icon


def drone_image():
    image = QSvgWidget(str(Path(__file__).with_name("drone.svg")))
    image.renderer().setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
    image.setAccessibleName("Illustration du quadricoptère")
    image.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
    image.setStyleSheet("background: transparent")
    return image


def paragraph(text):
    label = caption(text, "welcomeText")
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class Welcome(QScrollArea):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        sheet = QWidget()
        self.setWidget(sheet)
        outer = QVBoxLayout(sheet)
        outer.setContentsMargins(10, 8, 10, 12)
        outer.setSpacing(18)
        outer.addStretch()
        outer.addWidget(caption("Bienvenue dans PID Tune", "pageTitle"))
        self.drop = QFrame()
        self.drop.setObjectName("dropZone")
        row = QHBoxLayout(self.drop)
        row.setContentsMargins(30, 24, 16, 24)
        copy = QVBoxLayout()
        copy.setSpacing(13)
        copy.addWidget(caption("BLACKBOX   /   BETAFLIGHT", "step"))
        self.headline = caption("Analysez votre premier vol", "title")
        self.headline.setWordWrap(True)
        copy.addWidget(self.headline)
        self.hint = paragraph(
            "Déposez ici un ou plusieurs fichiers Blackbox (.bbl ou .bfl). L’analyse démarre automatiquement sur votre ordinateur."
        )
        copy.addWidget(self.hint)
        self.browse = QPushButton(icon("plus", "#ffffff"), "Choisir mes fichiers")
        self.browse.setObjectName("primary")
        self.browse.clicked.connect(host.choose)
        actions = QHBoxLayout()
        actions.addWidget(self.browse)
        actions.addWidget(caption("Ctrl+O", "muted"))
        actions.addStretch()
        copy.addLayout(actions)
        row.addLayout(copy, 6)
        self.drone = drone_image()
        row.addWidget(self.drone, 5)
        outer.addWidget(self.drop)

        steps = QHBoxLayout()
        steps.setSpacing(14)
        for i, (symbol, title, text) in enumerate(
            (
                (
                    "file",
                    "Importer",
                    "Sélectionnez vos journaux de vol ou découvrez un exemple.",
                ),
                (
                    "pulse",
                    "Analyser",
                    "Repérez les vibrations et les écarts entre vos commandes et les mouvements du drone.",
                ),
                (
                    "tune",
                    "Améliorer",
                    "Examinez les réglages concernés et comparez deux vols pour vérifier les effets d’un changement.",
                ),
            ),
            1,
        ):
            card = QFrame()
            card.setObjectName("stepCard")
            column = QVBoxLayout(card)
            column.setContentsMargins(18, 18, 18, 18)
            column.setSpacing(10)
            top = QHBoxLayout()
            image = QLabel()
            image.setPixmap(icon(symbol, "#77afff", 22).pixmap(22, 22))
            top.addWidget(image)
            top.addStretch()
            top.addWidget(caption(f"0{i}", "step"))
            column.addLayout(top)
            column.addWidget(caption(title, "cardTitle"))
            column.addWidget(paragraph(text))
            column.addStretch()
            steps.addWidget(card, 1)
        outer.addLayout(steps)
        links = QHBoxLayout()
        self.example = QPushButton(icon("drone"), "Découvrir un vol exemple")
        self.example.clicked.connect(self.open_example)
        self.help = QPushButton(icon("book"), "Comment enregistrer un vol ?")
        self.help.clicked.connect(self.recording_help)
        for button in (self.example, self.help):
            button.setObjectName("learn")
            links.addWidget(button)
        links.addStretch()
        outer.addLayout(links)
        outer.addStretch()

    def open_example(self):
        path = example_folder() / EXAMPLES[0]
        if path.is_file():
            self.host.load([path])
        else:
            self.headline.setText("Exemple AOS Mini introuvable")
            self.hint.setText(
                f"Choisissez {path.name} dans le dossier data/blackbox/chirp du projet ou ouvrez votre propre journal Blackbox."
            )

    def recording_help(self):
        QMessageBox.information(
            self,
            "Enregistrer un vol Blackbox",
            "1. Dans Betaflight Configurator, ouvrez Blackbox et vérifiez que le contrôleur dispose d’un support de stockage avec de l’espace libre.\n\n"
            "2. Activez l’enregistrement des vols sur ce support et sauvegardez la configuration. Enregistrez un vol habituel.\n\n"
            "3. Après le vol, récupérez le journal depuis la mémoire du contrôleur ou sa carte SD. Déposez le fichier BBL ou BFL dans PID Tune.",
        )

    def highlight(self, active):
        self.drop.setProperty("dragging", active)
        self.drop.style().unpolish(self.drop)
        self.drop.style().polish(self.drop)
        self.drop.update()

    def importing(self, paths):
        self.example.setEnabled(False)
        self.browse.setEnabled(False)
        self.headline.setText("Import en cours…")
        self.hint.setText(f"Lecture de {paths[0].name} · 1 / {len(paths)}")

    def ready(self, error):
        self.example.setEnabled(True)
        self.browse.setEnabled(True)
        if error:
            self.headline.setText("Import interrompu")
            self.hint.setText(error)
