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

from pid_tune import i18n

from ..analysis.witnesses import source
from ..storage.profiles import setting_history
from .configuration import ConfigurationDialog
from .maneuvers import table
from .navigation import caption
from .recurrence import TITLE, Recurrence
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
        self.setWindowTitle(i18n.text("Setting history"))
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
        layout.addWidget(caption(i18n.text("SETTINGS   /   HISTORY"), "step"))
        layout.addWidget(
            caption(f"{row.label} · {view.axis.currentText()}", "cardTitle")
        )
        intro = paragraph("")
        layout.addWidget(intro)
        if not self.active:
            intro.setText(
                i18n.text(
                    "Match this flight and the other logs of the same drone to a profile in My drones. An identical name in two files is not enough."
                )
            )
        else:
            intro.setText(
                i18n.text(
                    "Active flight · {0}   — Values recorded on this profile, from the most recent date declared to the oldest. Flights without date are grouped at the end. A dash indicates an unknown value."
                ).format(f"{row.current}")
            )
        self.grid = table(
            [
                i18n.text("Log date"),
                i18n.text("File · Session"),
                i18n.text("Value"),
                i18n.text("Source"),
            ]
        )
        self.grid.setShowGrid(False)
        self.grid.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.grid.setStyleSheet(
            "QTableWidget {selection-background-color:#1b2c45;} QTableWidget::item {border-bottom:1px solid #273547; padding:6px;}"
        )
        self.grid.setAccessibleName(i18n.text("History of the flight adjustment"))
        self.grid.verticalHeader().setDefaultSectionSize(42)
        for col in (0, 3):
            self.grid.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        rows = []
        for f in self.flights:
            value = next(r.current for r in build(f.log, {}, axis) if r.key == row.key)
            state = (
                i18n.text("Active flight")
                if f is self.active
                else i18n.text("My flights")
                if f.key in self.live
                else i18n.text("Library")
            )
            rows.append(
                (
                    recorded(f.log) or i18n.text("No date"),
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
        self.recurrence = QPushButton(TITLE)
        self.recurrence.setEnabled(
            bool(self.active) and sum(f.key in self.live for f in flights) >= 2
        )
        self.recurrence.setToolTip(
            i18n.text("Import at least two flights associated with the same profile.")
        )
        self.recurrence.clicked.connect(self.show_recurrence)
        layout.addWidget(self.recurrence)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.manage = QPushButton(i18n.text("My drones"))
        self.manage.clicked.connect(lambda: self.done(2))
        buttons.addWidget(self.manage)
        self.trends = QPushButton(i18n.text("Multi-flight trends"))
        self.trends.setEnabled(sum(f.key in self.live for f in flights) >= 2)
        self.trends.setToolTip(
            i18n.text("Import at least two flights associated with the same profile.")
        )
        self.trends.clicked.connect(self.show_trends)
        buttons.addWidget(self.trends)
        buttons.addStretch()
        self.details = QPushButton(i18n.text("Compare settings"))
        self.details.clicked.connect(self.inspect)
        self.compare = QPushButton(i18n.text("Before / After →"))
        self.compare.setObjectName("primary")
        self.compare.clicked.connect(self.accept)
        close = QPushButton(i18n.text("Close"))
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
            message = i18n.text(
                "Only this flight is associated with the profile. Add another flight from My drones."
            )
        elif not pair:
            message = i18n.text("Choose another flight as reference A.")
        elif not self.compare.isEnabled():
            message = i18n.text(
                "The settings remain searchable. To compare maneuvers, import both logs with Ctrl+O."
            )
        else:
            a, b = recorded(self.selected.log), recorded(self.active.log)
            message = i18n.text(
                "A · Selected line B · Active flight. Check equipment and other settings before interpreting deviations."
            )
            if a and b and a.endswith("UTC") == b.endswith("UTC") and a > b:
                message = i18n.text(
                    "The selected Flight A is more recent than the active Flight B. Check the order of flights before the comparison."
                )
        self.tip.setText(message)

    def show_recurrence(self):
        host = self.view.host
        sessions = [
            host.before_after.flights[self.live[f.key]]
            for f in self.flights
            if f.key in self.live
        ]
        Recurrence(self, host.cache, sessions, self.active.key).run_analysis()

    def show_trends(self):
        from .trends import Trends

        selection = Trends(self, self.view).run_analysis()
        if selection:
            self.view.from_evidence(*selection)
            self.reject()

    def inspect(self):
        dialog = ConfigurationDialog(self, [self.selected, self.active], self.selected)
        dialog.exec()
        dialog.deleteLater()


def show_history(view):
    host = view.host
    try:
        flights = setting_history(host.cache, source(view.session))
    except (sqlite3.Error, OSError, ValueError) as exc:
        host.status.setText(i18n.text("Library not available · {0}").format(f"{exc}"))
        return
    dialog = SettingHistory(view, flights)
    result = dialog.exec()
    dialog.deleteLater()
    if result == 2:
        host.open_profiles()
    elif result == QDialog.DialogCode.Accepted and dialog.compare.isEnabled():
        host.before_after.from_settings(reference=dialog.live[dialog.selected.key])
