"""Guided, read-only flight trends opened from the selected setting."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHeaderView,
    QPushButton,
    QStyledItemDelegate,
    QTabBar,
    QVBoxLayout,
)

from ..advisor.filters import STAGES
from ..advisor.gains import KEYS
from ..analysis.trends import trends
from .analysis_dialog import AnalysisDialog, Worker
from .before_after import HELP, METRICS, number
from .context_advice import AdviceBar, trend_evidence
from .maneuvers import table
from .navigation import caption
from .ranges import RangePanel
from .stop_response import fill
from .welcome import paragraph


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


class Trends(AnalysisDialog):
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
            self,
            trends,
            view.host.cache,
            sessions,
            view.axis.currentData(),
            self.active,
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
        self.legend = paragraph(
            "Médianes par vol · Chaque barre va de zéro au maximum de sa colonne. Un tiret indique une mesure incomplète. Les écarts ne prouvent pas l’effet du réglage."
        )
        layout.addWidget(self.legend)
        self.ranges = None
        if view.rows[view.grid.currentRow()].key in (*KEYS, *STAGES):
            self.mode.addTab("Fourchettes")
            self.ranges = RangePanel(history, view)
            self.ranges.hide()
            layout.addWidget(self.ranges, 1)
        self.axis = view.axis.currentData()
        self.setting = (
            view.groups.currentIndex(),
            view.rows[view.grid.currentRow()].key,
        )
        self.close_button = QPushButton("Annuler")
        self.close_button.clicked.connect(self.reject)
        self.advice = AdviceBar(self, view.host, view.session)
        layout.addLayout(self.advice)
        self.mode.currentChanged.connect(self.draw)

    def draw(self):
        totals, paired = self.worker.result
        if self.ranges:
            audit = self.mode.currentIndex() == 2
            self.grid.setVisible(not audit)
            self.legend.setVisible(not audit)
            self.ranges.setVisible(audit)
            if audit:
                self.message.setText(self.ranges.draw(paired))
                self.advice.update_evidence(
                    trend_evidence(self.axis, self.setting, paired, self.active)
                )
                return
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
        self.advice.update_evidence(
            trend_evidence(self.axis, self.setting, paired, self.active)
            if self.mode.currentIndex()
            else None
        )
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
