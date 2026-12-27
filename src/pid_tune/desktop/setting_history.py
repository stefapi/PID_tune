"""Read recorded settings across imports without reopening the Blackbox files."""

import sqlite3
from datetime import UTC, datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QVBoxLayout,
)

from ..analysis.witnesses import source
from ..storage.profiles import setting_history
from .configuration import ConfigurationDialog
from .maneuvers import table
from .navigation import caption
from .setting_rows import advanced, filters, gains
from .stop_response import fill
from .welcome import paragraph


def recorded(log):
    try:
        date = datetime.fromisoformat(log.get("start_datetime") or "")
        if date.tzinfo:
            return date.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
        return date.strftime("%Y-%m-%d %H:%M:%S")
    except ValueError, OverflowError:
        return ""


class SettingHistory(QDialog):
    def __init__(self, view, flights):
        super().__init__(view)
        self.setWindowTitle("Historique du réglage")
        self.resize(930, 510)
        self.view = view
        self.live = {source(s): i for i, s in enumerate(view.host.before_after.flights)}
        self.flights = sorted(flights, key=lambda f: recorded(f.log), reverse=True)
        self.active = next((f for f in flights if f.key == source(view.session)), None)
        row = view.rows[view.grid.currentRow()]
        axis = view.axis.currentData()
        build = (gains, filters, advanced)[view.groups.currentIndex()]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(14)
        layout.addWidget(caption("RÉGLAGES   /   HISTORIQUE", "step"))
        layout.addWidget(
            caption(f"{row.label} · {view.axis.currentText()}", "cardTitle")
        )
        intro = paragraph("")
        layout.addWidget(intro)
        if not self.active:
            intro.setText(
                "Associez ce vol et les autres journaux du même drone à un profil dans Mes drones. Un nom identique dans deux fichiers ne suffit pas."
            )
        else:
            intro.setText(
                f"Vol actif · {row.current}   —   Valeurs enregistrées sur ce profil, de la date déclarée la plus récente à la plus ancienne. Les vols sans date sont regroupés à la fin. Un tiret indique une valeur inconnue."
            )
        self.grid = table(["Date du journal", "Fichier · Session", "Valeur", "Source"])
        self.grid.setShowGrid(False)
        self.grid.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.grid.setStyleSheet(
            "QTableWidget {selection-background-color:#1b2c45;} QTableWidget::item {border-bottom:1px solid #273547; padding:6px;}"
        )
        self.grid.setAccessibleName("Historique du réglage par vol")
        self.grid.verticalHeader().setDefaultSectionSize(42)
        for col in (0, 3):
            self.grid.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        rows = []
        for f in self.flights:
            value = next(r.current for r in build(f.log, {}, axis) if r.key == row.key)
            state = (
                "Vol actif"
                if f is self.active
                else "Import actuel"
                if f.key in self.live
                else "Bibliothèque"
            )
            rows.append(
                (
                    recorded(f.log) or "Sans date",
                    f"{f.log['file']} · {f.log['index']}",
                    value,
                    state,
                )
            )
        fill(self.grid, rows)
        layout.addWidget(self.grid, 1)
        self.grid.setVisible(bool(flights))
        self.tip = paragraph("")
        layout.addWidget(self.tip)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.manage = QPushButton("Mes drones")
        self.manage.clicked.connect(lambda: self.done(2))
        buttons.addWidget(self.manage)
        self.trends = QPushButton("Tendances multivols")
        self.trends.setEnabled(sum(f.key in self.live for f in flights) >= 2)
        self.trends.setToolTip(
            "Importez ensemble au moins deux vols associés au même profil."
        )
        self.trends.clicked.connect(self.show_trends)
        buttons.addWidget(self.trends)
        buttons.addStretch()
        self.details = QPushButton("Comparer les réglages")
        self.details.clicked.connect(self.inspect)
        self.compare = QPushButton("Avant / Après  →")
        self.compare.setObjectName("primary")
        self.compare.clicked.connect(self.accept)
        close = QPushButton("Fermer")
        close.clicked.connect(self.reject)
        for button in (self.details, self.compare, close):
            buttons.addWidget(button)
            button.setAutoDefault(False)
        self.grid.currentCellChanged.connect(self.select)
        # Prefer the nearest previous recording when its date is known.
        index = next((i for i, f in enumerate(self.flights) if f is not self.active), 0)
        if self.active:
            previous = self.flights.index(self.active) + 1
            if previous < len(self.flights) and recorded(self.flights[previous].log):
                index = previous
        self.grid.setCurrentCell(index, 0)
        self.select()

    def select(self):
        i = self.grid.currentRow()
        self.selected = self.flights[i] if i >= 0 else None
        pair = self.selected is not None and self.selected is not self.active
        self.details.setEnabled(pair)
        self.compare.setEnabled(pair and self.selected.key in self.live)
        if not self.active:
            message = ""
        elif len(self.flights) == 1:
            message = "Seul ce vol est associé au profil. Ajoutez un autre vol depuis Mes drones."
        elif not pair:
            message = "Choisissez un autre vol comme référence A."
        elif not self.compare.isEnabled():
            message = "Les réglages restent consultables. Pour comparer les gestes, importez les deux journaux ensemble avec Ctrl+O."
        else:
            a, b = recorded(self.selected.log), recorded(self.active.log)
            message = "A · Ligne sélectionnée     B · Vol actif. Vérifiez le matériel et les autres réglages avant d’interpréter les écarts."
            if a and b and a.endswith("UTC") == b.endswith("UTC") and a > b:
                message = "Le vol A sélectionné est plus récent que le vol actif B. Vérifiez l’ordre des vols avant la comparaison."
        self.tip.setText(message)

    def show_trends(self):
        from .trends import Trends

        dialog = Trends(self, self.view)
        dialog.worker.start()
        dialog.exec()
        dialog.worker.requestInterruption()
        dialog.worker.wait()
        dialog.deleteLater()

    def inspect(self):
        dialog = ConfigurationDialog(self, [self.selected, self.active], self.selected)
        dialog.exec()
        dialog.deleteLater()


def show_history(view):
    host = view.host
    try:
        flights = setting_history(host.cache, source(view.session))
    except (sqlite3.Error, OSError, ValueError) as exc:
        host.status.setText(f"Bibliothèque indisponible · {exc}")
        return
    dialog = SettingHistory(view, flights)
    result = dialog.exec()
    dialog.deleteLater()
    if result == 2:
        host.open_profiles()
    elif result == QDialog.DialogCode.Accepted and dialog.compare.isEnabled():
        host.before_after.from_settings(reference=dialog.live[dialog.selected.key])
