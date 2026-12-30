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

from pid_tune import i18n

from ..advisor.filters import STAGES
from ..advisor.gains import KEYS
from ..analysis.trends import trends
from .analysis_dialog import AnalysisDialog, Worker
from .before_after import HELP, METRICS, number
from .context_advice import AdviceBar, trend_evidence
from .maneuvers import table
from .navigation import caption
from .ranges import RangePanel
from .ranking import TITLE, FlightRanking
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
        self.setWindowTitle(i18n.text("Multi-flight trends"))
        self.resize(1060, 625)
        self.active = history.active.key
        self.rows = [
            (f.key, [history.grid.item(i, j).text() for j in range(3)])
            for i, f in enumerate(history.flights)
            if f.key in history.live
        ]
        self.rows.sort(key=lambda r: (r[1][0] == i18n.text("No date"), r[1][0]))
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
        layout.addWidget(
            caption(
                i18n.text("SETTINGS / MULTI-FLIGHT TRENDS"),
                "step",
            )
        )
        label = view.rows[view.grid.currentRow()].label
        layout.addWidget(caption(f"{label} · {view.axis.currentText()}", "cardTitle"))
        self.mode = QTabBar()
        self.mode.addTab(i18n.text("All stops"))
        self.mode.addTab(i18n.text("Maneuvers common to active flight"))
        self.mode.setEnabled(False)
        layout.addWidget(self.mode)
        self.message = paragraph(
            i18n.text("Search for free Acro stops on imported flights...")
        )
        self.message.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:12px; color:#e4edfa"
        )
        layout.addWidget(self.message)
        self.grid = table(
            [
                i18n.text("Flight · Session"),
                i18n.text("Setting"),
                i18n.text("Stops"),
                i18n.text("Rebound"),
                i18n.text("Stabilization"),
                i18n.text("Tracking error"),
                i18n.text("D-term noise", context="trends"),
            ]
        )
        self.grid.setAccessibleName(i18n.text("Median per flight"))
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
            i18n.text(
                "Medians per flight · Each bar goes from zero to the maximum of its column. A dash indicates an incomplete measurement. The deviations do not prove the effect of the setting."
            )
        )
        layout.addWidget(self.legend)
        self.ranges = None
        if view.rows[view.grid.currentRow()].key in (*KEYS, *STAGES):
            self.mode.addTab(i18n.text("Ranges"))
            self.ranges = RangePanel(history, view)
            self.ranges.hide()
            layout.addWidget(self.ranges, 1)
        self.rank_tab = self.mode.addTab(TITLE)
        self.ranking = FlightRanking(history, self.rows, view.axis.currentText())
        self.ranking.hide()
        layout.addWidget(self.ranking, 1)
        self.axis = view.axis.currentData()
        self.setting = (
            view.groups.currentIndex(),
            view.rows[view.grid.currentRow()].key,
        )
        self.close_button = QPushButton(i18n.text("Cancel"))
        self.close_button.clicked.connect(self.reject)
        self.advice = AdviceBar(self, view.host, view.session)
        layout.addLayout(self.advice)
        self.mode.currentChanged.connect(self.draw)

    def draw(self):
        totals, paired = self.worker.result
        ranking = self.mode.currentIndex() == self.rank_tab
        audit = self.ranges is not None and self.mode.currentIndex() == 2
        self.grid.setVisible(not audit and not ranking)
        self.legend.setVisible(not audit and not ranking)
        self.ranking.setVisible(ranking)
        if self.ranges:
            self.ranges.setVisible(audit)
            if audit:
                self.message.setText(self.ranges.draw(paired))
                self.advice.update_evidence(
                    trend_evidence(self.axis, self.setting, paired, self.active)
                )
                return
        common = paired[self.active].count
        if ranking:
            self.ranking.paired = paired
            self.ranking.draw()
            self.advice.update_evidence(None)
            self.message.setText(
                i18n.text("Common stops on this axis · {0}").format(common)
            )
            return
        if self.mode.currentIndex():
            data = paired
            if common:
                unit = (
                    i18n.text("matched stop", context="trends")
                    if common == 1
                    else i18n.text("matched stops", context="trends")
                )
                text = i18n.text(
                    "{0} {1} Each act retained from active flight is paired once in each other flight."
                ).format(f"{common}", f"{unit}")
                if common < 5:
                    text += i18n.text(
                        " Very few common maneuvers. Repeat the maneuvers before concluding."
                    )
            else:
                text = i18n.text(
                    "No group common to all flights. Try another axis or compare two flights in Before / After."
                )
        else:
            data = totals
            text = i18n.text(
                "The maneuvers and throttle may vary depending on the flight. Use common maneuvers to compare similar stops."
            )
            if not all(s.count for s in totals.values()):
                text += i18n.text(" Hover over the rows to see why.")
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
                    name
                    + "\n"
                    + date
                    + (i18n.text(" · active") if key == self.active else ""),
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
