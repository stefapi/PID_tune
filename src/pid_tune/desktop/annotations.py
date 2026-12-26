"""Manual review and explicit reassociation of detector revisions."""

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
)

from ..storage.annotations import Review
from .response import label

STATES = {
    "": "Sans décision",
    "confirmed": "Confirmé",
    "wrong": "Mal classé",
    "excluded": "Exclu",
}


def summary(review):
    return " · ".join(
        filter(
            None,
            (
                STATES[review.decision],
                review.correction,
                review.note,
                review.date + " UTC" if review.date else "",
            ),
        )
    )


class ReviewDialog(QDialog):
    def __init__(self, parent, title, history, orphans):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(630, 410)
        layout = QFormLayout(self)
        self.versions = QComboBox()
        self.items = [*history, Review()]
        for r in history:
            self.versions.addItem(
                f"Révision {r.revision} · {r.date} UTC · {STATES[r.decision]}"
            )
        self.versions.addItem("État initial · sans annotation")
        for key, r in orphans.items():
            self.versions.addItem(
                f"À réassocier · {key.method} · {key.kind} {key.axis} · {key.at_us / 1e6:.6f} s · trame {key.anchor}"
            )
            self.items.append(Review(r.decision, r.correction, r.note, source=key))
        layout.addRow("Restaurer ou associer", self.versions)
        self.decision = QComboBox()
        for key, name in STATES.items():
            self.decision.addItem(name, key)
        layout.addRow("Décision", self.decision)
        self.correction = QLineEdit()
        self.correction.setPlaceholderText(
            "Étiquette corrigée ou motif du faux positif"
        )
        layout.addRow("Correction", self.correction)
        self.note = QPlainTextEdit()
        layout.addRow("Note locale", self.note)
        info = label()
        info.setText(
            "Les gestes exclus ou mal classés restent visibles et sortent des diagnostics temporels. Une correction conserve la détection d’origine. Pour annuler une modification, choisir une révision puis enregistrer."
        )
        layout.addRow(info)
        actions = QDialogButtonBox()
        self.submit = QPushButton("Enregistrer")
        actions.addButton(self.submit, QDialogButtonBox.ButtonRole.AcceptRole)
        actions.addButton("Annuler", QDialogButtonBox.ButtonRole.RejectRole)
        actions.accepted.connect(self.accept)
        actions.rejected.connect(self.reject)
        layout.addRow(actions)
        self.versions.currentIndexChanged.connect(self.load)
        self.decision.currentIndexChanged.connect(self.update_state)
        self.correction.textChanged.connect(self.update_state)
        self.load(0)

    def load(self, index):
        item = self.items[index]
        self.decision.setCurrentIndex(self.decision.findData(item.decision))
        self.correction.setText(item.correction)
        self.note.setPlainText(item.note)
        self.update_state()

    def update_state(self):
        wrong = self.decision.currentData() == "wrong"
        self.correction.setEnabled(wrong)
        self.submit.setEnabled(not wrong or bool(self.correction.text().strip()))

    def value(self):
        return Review(
            self.decision.currentData(),
            self.correction.text() if self.correction.isEnabled() else "",
            self.note.toPlainText(),
            source=self.items[self.versions.currentIndex()].source,
        )
