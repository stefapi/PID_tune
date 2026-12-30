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

from pid_tune import i18n

from ..analysis.chain import LEGACY, chain
from .response import label
from .series import Curves, Series
from .trial import TrialDialog


class ChainDialog(QDialog):
    def __init__(self, parent, session, explorer=None):
        self.session = session
        self.explorer = explorer
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Filter Chain · Registered Configuration"))
        self.resize(960, 730)
        self.params = session.get("parameters", {})
        self.result = chain(session)
        layout = QVBoxLayout(self)
        self.title = label()
        self.title.setObjectName("eyebrow")
        layout.addWidget(self.title)
        firmware = session.get("firmware") or i18n.text("Firmware unknown")
        model = self.result.layout
        if not model:
            self.title.setText(
                i18n.text(
                    "{0} · Unknown order · Raw settings without interpretation"
                ).format(f"{firmware}")
            )
            raw = QPlainTextEdit()
            raw.setReadOnly(True)
            raw.setPlainText(
                "\n".join(self.result.raw) or i18n.text("No recognized filter setting.")
            )
            layout.addWidget(raw)
            return
        self.title.setText(
            i18n.text(
                "{0} · Order checked in code · Activation according to header"
            ).format(f"{firmware}")
        )
        split = len(model.gyro)
        stages = self.result.stages
        path = label()
        gyro = " → ".join(s.name for s in stages[:split])
        dterm = " → ".join(s.name for s in stages[split:])
        if model is LEGACY:
            branch = i18n.text(
                "D (roll and pitch) Weighted setpoint - gyro → derived → gain D and TPA → {0}"
            ).format(f"{dterm}")
        else:
            branch = i18n.text(
                "D Gyro filtered → {0} → Reverse derivative → D gain"
            ).format(f"{dterm}")
        path.setText(
            i18n.text("Gyro   {0} → filtered gyro\n{1}").format(f"{gyro}", f"{branch}")
        )
        layout.addWidget(path)
        table = self.table = QTableWidget(len(stages), 6)
        table.setHorizontalHeaderLabels(
            [
                i18n.text("Branch"),
                i18n.text("Stage"),
                i18n.text("Type"),
                i18n.text("State"),
                i18n.text("Setting"),
                i18n.text("Theory"),
            ]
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
            state = {
                True: i18n.text("Enabled"),
                False: i18n.text("Off"),
                None: i18n.text("Unknown"),
            }[s.enabled]
            theory = (
                i18n.text("Curve")
                if s.modeled
                else i18n.text("Unmodelled")
                if s.enabled
                else "—"
            )
            for j, text in enumerate(
                (
                    i18n.text("Gyro") if i < split else "D",
                    s.name,
                    s.kind,
                    state,
                    s.setting,
                    theory,
                )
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
            i18n.text(
                "The curve describes only the selected stage at its nominal rate. Gyro before/after measures the complete chain on common windows."
            )
        )
        layout.addWidget(note)
        self.try_button = QPushButton(i18n.text("Try a variant..."))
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
                values.append(
                    i18n.text("{0} = {1} (conflict)").format(f"{alias}", f"{v}")
                )
        rate = f"{s.rate:g} Hz" if s.rate else i18n.text("unknown rate")
        self.sources.setText(f"{s.name} · {rate}    " + "  ·  ".join(values))
        if not s.modeled:
            reason = {
                False: i18n.text("Stage disabled"),
                None: i18n.text("Unknown or inconsistent configuration"),
                True: i18n.text("Stage not modelled at this rate"),
            }[s.enabled]
            if s.enabled and (
                s.kind == i18n.text("Adaptive") or i18n.text("throttle") in s.setting
            ):
                reason = i18n.text("Adaptive filter · no fixed response")
            self.plot.display([], (), "", reason)
            return
        hz = np.linspace(0, min(s.rate / 2, 4 * s.cutoff), 513)
        h = s.transfer(hz)
        attenuation = np.maximum(0, -20 * np.log10(abs(h)))
        phase = np.rad2deg(np.unwrap(np.angle(h)))
        self.plot.display(
            [Series(hz, (attenuation, phase))],
            (i18n.text("Atten. dB"), i18n.text("Phase °")),
            "Hz",
            "",
        )
