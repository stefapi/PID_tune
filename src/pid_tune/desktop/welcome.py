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

from pid_tune import i18n

from .guide import EXAMPLES, example_folder
from .navigation import caption, icon


def drone_image():
    image = QSvgWidget(str(Path(__file__).with_name("drone.svg")))
    image.renderer().setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
    image.setAccessibleName(i18n.text("Quadcopter illustration"))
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
        outer.addWidget(caption(i18n.text("Welcome to PID Tune"), "pageTitle"))
        self.drop = QFrame()
        self.drop.setObjectName("dropZone")
        row = QHBoxLayout(self.drop)
        row.setContentsMargins(30, 24, 16, 24)
        copy = QVBoxLayout()
        copy.setSpacing(13)
        copy.addWidget(caption("BLACKBOX   /   BETAFLIGHT", "step"))
        self.headline = caption(i18n.text("Analyze your first flight"), "title")
        self.headline.setWordWrap(True)
        copy.addWidget(self.headline)
        self.hint = paragraph(
            i18n.text(
                "Drop one or more Blackbox files here (.bbl or .bfl). Analysis starts automatically on your computer."
            )
        )
        copy.addWidget(self.hint)
        self.browse = QPushButton(icon("plus", "#ffffff"), i18n.text("Choose files"))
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
                    i18n.text("Import"),
                    i18n.text("Select your flight logs or find an example."),
                ),
                (
                    "pulse",
                    i18n.text("Analyze"),
                    i18n.text(
                        "Spot vibrations and see how closely your drone follows your stick inputs."
                    ),
                ),
                (
                    "tune",
                    i18n.text("Improve"),
                    i18n.text(
                        "Review the settings involved and compare two flights to verify the effects of a change."
                    ),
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
        self.example = QPushButton(
            icon("drone"),
            i18n.text("Explore a sample flight"),
        )
        self.example.clicked.connect(self.open_example)
        self.help = QPushButton(
            icon("book"),
            i18n.text("How do I record a flight?"),
        )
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
            self.headline.setText(i18n.text("Example AOS Mini not found"))
            self.hint.setText(
                i18n.text(
                    "Choose {0} in the data/blackbox/chirp folder of the project or open your own Blackbox log."
                ).format(f"{path.name}")
            )

    def recording_help(self):
        QMessageBox.information(
            self,
            i18n.text("Record a Blackbox flight"),
            i18n.text(
                "1. In Betaflight Configurator, open Blackbox and check that the controller has storage media with free space.\n\n2. Enable flight recording on this medium and save the configuration. Record a regular flight.\n\n3. After the flight, retrieve the log from the controller’s memory or SD card. Place the BBL or BFL file in PID Tune."
            ),
        )

    def highlight(self, active):
        self.drop.setProperty("dragging", active)
        self.drop.style().unpolish(self.drop)
        self.drop.style().polish(self.drop)
        self.drop.update()

    def importing(self, paths):
        self.example.setEnabled(False)
        self.browse.setEnabled(False)
        self.headline.setText(i18n.text("Import in progress..."))
        self.hint.setText(
            i18n.text("Reading {0} · 1 / {1}").format(
                f"{paths[0].name}", f"{len(paths)}"
            )
        )

    def ready(self, error):
        self.example.setEnabled(True)
        self.browse.setEnabled(True)
        if error:
            self.headline.setText(i18n.text("Import interrupted"))
            self.hint.setText(error)
