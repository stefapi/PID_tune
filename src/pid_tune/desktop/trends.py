"""Guided, read-only flight trends opened from the selected setting."""

from PySide6.QtCore import Qt, QThread
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QStyledItemDelegate,
    QTabBar,
    QVBoxLayout,
)

from ..analysis.trends import trends
from .before_after import ERRORS, HELP, METRICS, number
from .maneuvers import table
from .navigation import caption
from .stop_response import fill
from .welcome import paragraph


class Worker(QThread):
    def __init__(self, parent, *args):
        super().__init__(parent)
        self.args = args
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = trends(*self.args, cancelled=self.isInterruptionRequested)
        except InterruptedError:
            pass
        except ERRORS as exc:
            self.error = str(exc)


class Bars(QStyledItemDelegate):
    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        fraction = index.data(Qt.ItemDataRole.UserRole)
        if fraction is None:
            return
        track = option.rect.adjusted(8, option.rect.height() - 11, -8, -7)
        painter.fillRect(track, QColor("#2b3b51"))
        track.setWidth(round(track.width() * fraction))
        painter.fillRect(track, QColor("#54d6bc" if index.column() != 6 else "#ffb660"))


class Trends(QDialog):
    def __init__(self, history, view):
        super().__init__(history)
        self.setWindowTitle("Tendances multivols")
        self.resize(1060, 625)
        self.active = history.active.key
        self.rows = [
            (f.key, [history.grid.item(i, j).text() for j in range(3)])
            for i, f in enumerate(history.flights)
            if f.key in history.live
        ]
        self.rows.sort(key=lambda r: (r[1][0] == "Sans date", r[1][0]))
        sessions = [
            view.host.before_after.flights[history.live[k]] for k, _ in self.rows
        ]
        self.worker = Worker(
            self, view.host.cache, sessions, view.axis.currentData(), self.active
        )
        self.worker.finished.connect(self.finished_analysis)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(14)
        layout.addWidget(caption("RÉGLAGES   /   TENDANCES MULTIVOLS", "step"))
        label = view.rows[view.grid.currentRow()].label
        layout.addWidget(caption(f"{label} · {view.axis.currentText()}", "cardTitle"))
        self.mode = QTabBar()
        self.mode.addTab("Tous les arrêts")
        self.mode.addTab("Gestes communs au vol actif")
        self.mode.setEnabled(False)
        layout.addWidget(self.mode)
        self.message = paragraph(
            "Recherche des arrêts en Acro libre dans les vols importés…"
        )
        self.message.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:12px; color:#e4edfa"
        )
        layout.addWidget(self.message)
        self.grid = table(
            [
                "Vol · Session",
                "Réglage",
                "Arrêts",
                "Rebond",
                "Stabilisation",
                "Erreur de suivi",
                "Bruit D",
            ]
        )
        self.grid.setAccessibleName("Médianes par vol")
        self.grid.setShowGrid(False)
        self.grid.setItemDelegate(Bars(self.grid))
        self.grid.verticalHeader().setDefaultSectionSize(58)
        self.grid.setStyleSheet(
            "QTableWidget {selection-background-color:#1b2c45;} QTableWidget::item {border-bottom:1px solid #273547; padding:6px;}"
        )
        header = self.grid.horizontalHeader()
        header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        header.setMinimumSectionSize(108)
        for i in (0, 1, 2):
            header.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
            self.grid.setColumnWidth(i, (260, 130, 108)[i])
        for i, help_text in enumerate(HELP, 3):
            self.grid.horizontalHeaderItem(i).setToolTip(help_text)
        layout.addWidget(self.grid, 1)
        layout.addWidget(
            paragraph(
                "Médianes par vol · Chaque barre va de zéro au maximum de sa colonne. Un tiret indique une mesure incomplète. Les écarts ne prouvent pas l’effet du réglage."
            )
        )
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        buttons.addStretch()
        self.close_button = QPushButton("Annuler")
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.close_button)
        self.mode.currentChanged.connect(self.draw)

    def done(self, result):
        if self.worker.isRunning():
            self.worker.requestInterruption()
            self.close_button.setEnabled(False)
            self.message.setText("Annulation en cours…")
            return
        super().done(result)

    def finished_analysis(self):
        if not self.close_button.isEnabled():
            self.reject()
            return
        self.close_button.setText("Fermer")
        if not self.worker.result:
            self.message.setText(self.worker.error or "Analyse interrompue.")
            return
        self.mode.setEnabled(True)
        self.draw()

    def draw(self):
        totals, paired = self.worker.result
        common = paired[self.active].count
        if self.mode.currentIndex():
            data = paired
            if common:
                unit = "arrêt retenu" if common == 1 else "arrêts retenus"
                text = f"{common} {unit} par vol. Chaque geste retenu du vol actif est apparié une seule fois dans chaque autre vol."
                if common < 5:
                    text += " Très peu de gestes communs. Répétez les manœuvres avant de conclure."
            else:
                text = "Aucun groupe commun à tous les vols. Essayez un autre axe ou comparez deux vols dans Avant / Après."
        else:
            data = totals
            text = "Les gestes et les gaz peuvent varier selon le vol. Utilisez les gestes communs pour comparer des arrêts similaires."
            if not all(s.count for s in totals.values()):
                text += " Survolez les lignes sans arrêt pour connaître la raison."
        self.message.setText(text)
        rows = []
        for key, (date, name, value) in self.rows:
            stats = data[key]
            values = [
                "—" if n is None else number(n) + unit
                for n, (_, unit) in zip(stats.metrics, METRICS, strict=True)
            ]
            rows.append(
                [
                    name + "\n" + date + (" · actif" if key == self.active else ""),
                    value,
                    str(stats.count),
                    *values,
                ]
            )
        fill(self.grid, rows)
        for col in range(4):
            high = max(s.metrics[col] or 0 for s in data.values())
            for i, (key, _) in enumerate(self.rows):
                n = data[key].metrics[col]
                if n is not None and high:
                    self.grid.item(i, col + 3).setData(
                        Qt.ItemDataRole.UserRole, n / high
                    )
        for i, (key, _) in enumerate(self.rows):
            if totals[key].reason:
                for j in range(self.grid.columnCount()):
                    self.grid.item(i, j).setToolTip(totals[key].reason)
            if key == self.active:
                self.grid.setCurrentCell(i, 0)
