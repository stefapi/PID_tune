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

from pid_tune import i18n

from ..storage.annotations import Review
from .response import label

STATES = {
    "": i18n.text("No decision"),
    "confirmed": i18n.text("Confirmed"),
    "wrong": i18n.text("Misclassified"),
    "excluded": i18n.text("Excluded"),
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
                i18n.text("Review {0} · {1} UTC · {2}").format(
                    f"{r.revision}", f"{r.date}", f"{STATES[r.decision]}"
                )
            )
        self.versions.addItem(i18n.text("Initial status · without annotation"))
        for key, r in orphans.items():
            self.versions.addItem(
                i18n.text(
                    "To be re-associated · {0} · {1} {2} · {3} s · frame {4}"
                ).format(
                    f"{key.method}",
                    f"{key.kind}",
                    f"{key.axis}",
                    f"{key.at_us / 1000000.0:.6f}",
                    f"{key.anchor}",
                )
            )
            self.items.append(Review(r.decision, r.correction, r.note, source=key))
        layout.addRow(i18n.text("Restore or associate"), self.versions)
        self.decision = QComboBox()
        for key, name in STATES.items():
            self.decision.addItem(name, key)
        layout.addRow(i18n.text("Decision"), self.decision)
        self.correction = QLineEdit()
        self.correction.setPlaceholderText(
            i18n.text("Corrected label or false positive pattern")
        )
        layout.addRow(i18n.text("Correction"), self.correction)
        self.note = QPlainTextEdit()
        layout.addRow(i18n.text("Local Note"), self.note)
        info = label()
        info.setText(
            i18n.text(
                "Excluded or misclassified maneuvers remain visible and leave the temporal diagnosis. A correction keeps the original detection. To cancel a modification, choose a revision and then save."
            )
        )
        layout.addRow(info)
        actions = QDialogButtonBox()
        self.submit = QPushButton(i18n.text("Save"))
        actions.addButton(self.submit, QDialogButtonBox.ButtonRole.AcceptRole)
        actions.addButton(i18n.text("Cancel"), QDialogButtonBox.ButtonRole.RejectRole)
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
