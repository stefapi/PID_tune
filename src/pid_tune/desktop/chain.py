"""Read-only view of the recorded filter configuration."""

import numpy as np
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHeaderView,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..analysis.chain import LEGACY, chain
from .response import label
from .series import Curves, Series
from .trial import TrialDialog


class ChainDialog(QDialog):
    def __init__(self, parent, session, explorer=None):
        self.session = session
        self.explorer = explorer
        super().__init__(parent)
        self.setWindowTitle("Chaîne de filtrage · Configuration enregistrée")
        self.resize(960, 730)
        self.params = session.get("parameters", {})
        self.result = chain(session)
        layout = QVBoxLayout(self)
        self.title = label()
        self.title.setObjectName("eyebrow")
        layout.addWidget(self.title)
        firmware = session.get("firmware") or "Firmware inconnu"
        model = self.result.layout
        if not model:
            self.title.setText(
                f"{firmware} · Ordre inconnu · Réglages bruts sans interprétation"
            )
            raw = QPlainTextEdit()
            raw.setReadOnly(True)
            raw.setPlainText(
                "\n".join(self.result.raw) or "Aucun réglage de filtre reconnu."
            )
            layout.addWidget(raw)
            return
        self.title.setText(
            f"{firmware} · Ordre vérifié dans le code · Activation selon l’en-tête"
        )
        split = len(model.gyro)
        stages = self.result.stages
        path = label()
        gyro = " → ".join(s.name for s in stages[:split])
        dterm = " → ".join(s.name for s in stages[split:])
        if model is LEGACY:
            branch = f"D (roulis et tangage)   Consigne pondérée − gyro → dérivée → gain D et TPA → {dterm}"
        else:
            branch = f"D   Gyro filtré → {dterm} → dérivée inversée → gain D"
        path.setText(f"Gyro   {gyro} → gyro filtré\n{branch}")
        layout.addWidget(path)
        table = self.table = QTableWidget(len(stages), 6)
        table.setHorizontalHeaderLabels(
            ["Branche", "Étage", "Type", "État", "Réglage", "Théorie"]
        )
        table.verticalHeader().hide()
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        for i, s in enumerate(stages):
            state = {True: "Activé", False: "Désactivé", None: "Inconnu"}[s.enabled]
            theory = "Courbe" if s.modeled else "Non modélisé" if s.enabled else "—"
            for j, text in enumerate(
                ("Gyro" if i < split else "D", s.name, s.kind, state, s.setting, theory)
            ):
                item = QTableWidgetItem(text)
                if j == 3:
                    item.setForeground(
                        QColor(
                            {True: "#5de0cb", False: "#a7b6ca", None: "#ffba62"}[
                                s.enabled
                            ]
                        )
                    )
                table.setItem(i, j, item)
        layout.addWidget(table, 1)
        self.sources = label()
        layout.addWidget(self.sources)
        self.plot = Curves()
        layout.addWidget(self.plot)
        note = label()
        note.setObjectName("muted")
        note.setText(
            "La courbe décrit uniquement l’étage sélectionné à sa cadence nominale. « Gyro avant / après » mesure la chaîne complète sur les fenêtres communes."
        )
        layout.addWidget(note)
        self.try_button = QPushButton("Essayer une variante…")
        self.try_button.setObjectName("primary")
        self.try_button.clicked.connect(self.open_trial)
        layout.addWidget(self.try_button)
        table.currentCellChanged.connect(self.select)
        table.setCurrentCell(next((i for i, s in enumerate(stages) if s.modeled), 0), 0)

    def open_trial(self):
        stage = self.result.stages[self.table.currentRow()]
        dialog = TrialDialog(self, self.session, stage, self.explorer)
        dialog.exec()
        dialog.deleteLater()

    def select(self, row, *_):
        self.try_button.setEnabled(row >= 0 and self.result.stages[row].modeled)
        if row < 0:
            return
        s = self.result.stages[row]
        values = []
        for key in (*s.sources, "looptime", "pid_process_denom"):
            p = self.params.get(key, {})
            raw = p.get("raw")
            source = p.get("source") or key
            values.append(f"{source} = {raw if raw is not None else 'absent'}")
            for alias, v in p.get("conflict", {}).items():
                values.append(f"{alias} = {v} (conflit)")
        rate = f"{s.rate:g} Hz" if s.rate else "cadence inconnue"
        self.sources.setText(f"{s.name} · {rate}    " + "  ·  ".join(values))
        if not s.modeled:
            reason = {
                False: "Étage désactivé",
                None: "Configuration inconnue ou incohérente",
                True: "Étage non modélisé à cette cadence",
            }[s.enabled]
            if s.enabled and (s.kind == "Adaptatif" or "gaz" in s.setting):
                reason = "Filtre adaptatif · aucune réponse fixe"
            self.plot.display([], (), "", reason)
            return
        hz = np.linspace(0, min(s.rate / 2, 4 * s.cutoff), 513)
        h = s.transfer(hz)
        attenuation = np.maximum(0, -20 * np.log10(abs(h)))
        phase = np.rad2deg(np.unwrap(np.angle(h)))
        self.plot.display(
            [Series(hz, (attenuation, phase))], ("Attén. dB", "Phase °"), "Hz", ""
        )
