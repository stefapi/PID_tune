"""Guided Betaflight settings with context for the selected axis."""

from dataclasses import replace

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QScrollArea,
    QTabBar,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..advisor.personal import parameter_key
from .advisor import simulator_notice
from .flight_plan import setting_plan, show_plan
from .health import badge, card
from .maneuvers import table
from .navigation import caption
from .setting_rows import GAINS, ROUTES, advanced, filters, gains
from .welcome import paragraph

AXES = {
    "roll": i18n.text("Roll", context="guided_settings"),
    "pitch": i18n.text("Pitch", context="guided_settings"),
    "yaw": i18n.text("Yaw", context="guided_settings"),
}


class GuidedSettings(QScrollArea):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.session = None
        self.origin = None
        self.rows = []
        self.context = None
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 8, 6, 6)
        layout.setSpacing(18)
        self.banner = paragraph("")
        self.banner.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:16px; color:#e4edfa"
        )
        layout.addWidget(self.banner)
        self.columns = QHBoxLayout()
        self.columns.setSpacing(18)
        layout.addLayout(self.columns, 1)
        left = card(self.columns, "", 3)
        left.itemAt(0).widget().hide()
        self.groups = QTabBar()
        self.groups.setStyleSheet("QTabBar::tab { padding: 12px 7px; }")
        for title in (
            i18n.text("PID and Feedforward"),
            i18n.text("Filters and RPM"),
            i18n.text("Throttle and motors"),
        ):
            self.groups.addTab(title)
        left.addWidget(self.groups)
        line = QHBoxLayout()
        self.axis = QComboBox()
        for key, label in AXES.items():
            self.axis.addItem(label, key)
        line.addWidget(self.axis)
        line.addStretch()
        self.source = caption("", "muted")
        line.addWidget(self.source)
        left.addLayout(line)
        self.grid = table(
            [
                i18n.text("Setting"),
                i18n.text("Current"),
                i18n.text("Target"),
                i18n.text("Decision"),
            ]
        )
        self.grid.setShowGrid(False)
        self.grid.setMinimumHeight(300)
        self.grid.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.grid.verticalHeader().setMinimumSectionSize(44)
        self.grid.setStyleSheet(
            "QTableWidget {background:#131c29; border:0; selection-background-color:#1b2c45;} QTableWidget::item {border-bottom:1px solid #273547; padding:4px;}"
        )
        for i in (1, 2, 3):
            self.grid.horizontalHeader().setSectionResizeMode(
                i, QHeaderView.ResizeMode.ResizeToContents
            )
        self.grid.horizontalHeader().setMinimumSectionSize(85)
        self.grid.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        left.addWidget(self.grid, 1)
        note = caption(
            i18n.text(
                "A dash indicates an unknown value or no proposal.\nSelect a row to learn about its role."
            ),
            "muted",
        )
        note.setWordWrap(True)
        left.addWidget(note)
        right = card(self.columns, "", 2)
        right.setSpacing(12)
        self.title = right.itemAt(0).widget()
        self.title.setWordWrap(True)
        top = QHBoxLayout()
        self.scope = caption("", "step")
        top.addWidget(self.scope, 1)
        self.tag = caption("", "healthTag")
        top.addWidget(self.tag)
        right.insertLayout(0, top)
        self.role = paragraph("")
        right.addWidget(self.role)
        inset = QFrame()
        inset.setObjectName("inset")
        inset.setStyleSheet("QFrame#inset {background:#0d1521; border-radius:10px;}")
        values = QHBoxLayout(inset)
        self.current = caption("", "cardTitle")
        self.target = caption("", "entryTitle")
        for label, field in (
            (i18n.text("Present value"), self.current),
            (i18n.text("Target value"), self.target),
        ):
            column = QVBoxLayout()
            column.addWidget(caption(label, "muted"))
            field.setWordWrap(True)
            column.addWidget(field)
            values.addLayout(column, 1)
        right.addWidget(inset)
        self.reason = caption("", "entryTitle")
        right.addWidget(self.reason)
        self.why = paragraph("")
        right.addWidget(self.why)
        right.addWidget(caption(i18n.text("Next step"), "entryTitle"))
        self.tip = paragraph("")
        right.addWidget(self.tip)
        right.addStretch()
        self.history = QPushButton(i18n.text("Setting history"))
        self.history.clicked.connect(self.open_history)
        tools = QHBoxLayout()
        tools.addWidget(self.history)
        self.calibration = QPushButton(i18n.text("Personal calibration"))
        self.calibration.clicked.connect(self.open_calibration)
        tools.addWidget(self.calibration)
        right.addLayout(tools)
        self.diagnostic = QPushButton(i18n.text("See associated diagnosis"))
        self.diagnostic.clicked.connect(lambda: host.guided_check(self.check))
        right.addWidget(self.diagnostic)
        self.compare = QPushButton(i18n.text("Compare flights A and B →"))
        self.compare.setObjectName("primary")
        self.compare.clicked.connect(host.before_after.from_settings)
        right.addWidget(self.compare)
        self.grid.currentCellChanged.connect(self.detail)
        self.groups.currentChanged.connect(self.refresh)
        self.axis.currentIndexChanged.connect(self.refresh)
        host.dashboard.updated.connect(self.refresh)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.columns.setDirection(
            QBoxLayout.Direction.TopToBottom
            if self.viewport().width() < 900
            else QBoxLayout.Direction.LeftToRight
        )

    def open_calibration(self):
        from .personal import show_calibration

        if self.session and self.grid.currentRow() >= 0:
            show_calibration(self)

    def open_history(self):
        from .setting_history import show_history

        if self.session and self.grid.currentRow() >= 0:
            show_history(self)

    def current_plan(self):
        plan = setting_plan(
            self.session,
            self.axis.currentData(),
            self.groups.currentIndex(),
            self.rows[self.grid.currentRow()],
            self.check,
        )
        if self.context:
            evidence = self.context[0]
            plan = replace(
                plan,
                source=plan.source + "\n" + evidence.summary,
                after=evidence.follow_up + " " + plan.after,
            )
        return plan

    def prepare(self):
        if self.session and self.grid.currentRow() >= 0:
            show_plan(
                self.host, self.session, self.axis.currentData(), self.current_plan()
            )

    def focus(self, key):
        rule, _, axis = key.partition("/")
        if rule not in ROUTES or axis not in AXES:
            return
        self.context = None
        self.origin = key
        self.select_setting(axis, *ROUTES[rule])

    def from_evidence(self, evidence, setting):
        self.host.tabs.setCurrentWidget(self.host.settings)
        self.origin = None
        self.context = (evidence, setting, self.host.dashboard.generation)
        self.select_setting(evidence.axis, *setting)

    def select_setting(self, axis, group, selected):
        with QSignalBlocker(self.groups), QSignalBlocker(self.axis):
            self.groups.setCurrentIndex(group)
            self.axis.setCurrentIndex(self.axis.findData(axis))
        self.refresh(selected=selected)
        self.grid.scrollToItem(self.grid.currentItem())
        self.verticalScrollBar().setValue(0)

    def refresh(self, *_, selected=None):
        d = self.host.dashboard
        session = self.host.explorer.session
        if session is not self.session:
            self.session = session
            self.context = None
            self.origin = None
            with QSignalBlocker(self.groups), QSignalBlocker(self.axis):
                self.groups.setCurrentIndex(0)
                self.axis.setCurrentIndex(0)
            selected = "D"
        self.history.setEnabled(bool(session))
        session = session or {}
        self.source.setText(f"{i18n.text('Session')} {session.get('index', '—')}")
        plan = d.results.get("advisor", ({},))[0].get("plan", {})
        group = self.groups.currentIndex()
        axis = self.axis.currentData()
        if selected is None and self.grid.currentRow() >= 0:
            selected = self.rows[self.grid.currentRow()].key
        self.rows = list((gains, filters, advanced)[group](session, plan, axis))
        if any(r.exploratory for r in self.rows):
            message = i18n.text(
                "Low confidence · Orange values are unvalidated suggestions. Check alerts and then test one change at a time."
            )
        elif any(r.target != "—" for r in self.rows):
            message = i18n.text(
                "A test is proposed on this axis. Check the range and change only one setting at a time."
            )
        elif not plan and (
            d.pending or (d.worker and d.worker.generation == d.generation)
        ):
            message = i18n.text(
                "Analysis in progress. Keep your settings while checking the measurements."
            )
        else:
            message = i18n.text(
                "Keep your settings for now. No numeric targets are validated for this table."
            )
        if notice := simulator_notice(session):
            message = notice + "\n" + message
        self.default_message = message
        with QSignalBlocker(self.grid):
            for i in range(len(self.rows), self.grid.rowCount()):
                self.grid.cellWidget(i, 3).hide()
            self.grid.setRowCount(len(self.rows))
            index = 2 if group == 0 else 0
            for i, r in enumerate(self.rows):
                if r.key == selected:
                    index = i
                for j, text in enumerate((r.label, r.current, r.target, r.decision)):
                    item = QTableWidgetItem(text)
                    if j == 2 and r.exploratory:
                        item.setForeground(QColor("#ffc174"))
                        item.setToolTip(f"{r.decision} · {r.why}")
                    else:
                        item.setToolTip(text)
                    self.grid.setItem(i, j, item)
                cell = self.grid.cellWidget(i, 3)
                if cell is None:
                    cell = QWidget()
                    cell.setObjectName("decisionCell")
                    cell.setStyleSheet(
                        "QWidget#decisionCell { background:transparent; }"
                    )
                    line = QHBoxLayout(cell)
                    line.setSpacing(3)
                    line.setContentsMargins(3, 0, 4, 0)
                    line.addWidget(
                        caption("", "healthTag"), 0, Qt.AlignmentFlag.AlignVCenter
                    )
                    line.addStretch()
                    line.addWidget(caption("›", "muted"))
                    self.grid.setCellWidget(i, 3, cell)
                tag = cell.layout().itemAt(0).widget()
                badge(tag, r.decision, r.tone)
                # The table delegate reserves 4 px of padding on each side.
                size = cell.layout().sizeHint()
                size.setWidth(size.width() + 8)
                self.grid.item(i, 3).setSizeHint(size)
                self.grid.item(i, 3).setText("")
                self.grid.item(i, 3).setData(
                    Qt.ItemDataRole.AccessibleTextRole, r.decision
                )
            self.grid.setCurrentCell(index, 0)
        self.detail(index)

    def detail(self, index, *_):
        if index < 0:
            return
        row = self.rows[index]
        group = self.groups.currentIndex()
        axis = self.axis.currentData()
        self.calibration.setVisible(
            bool(self.session and not row.dynamic and parameter_key(row.key, axis))
        )
        if self.context:
            evidence, setting, generation = self.context
            if (
                generation != self.host.dashboard.generation
                or axis != evidence.axis
                or setting != (group, row.key)
            ):
                self.context = None
        self.banner.setText(
            self.default_message
            if not self.context
            else self.default_message
            + "\n"
            + evidence.summary
            + " "
            + evidence.follow_up
        )
        self.scope.setText(i18n.text("AXIS ") + AXES[axis].split()[0].upper())
        self.title.setText(
            f"{row.label} · {GAINS[row.key][0]}" if group == 0 else row.label
        )
        badge(self.tag, row.decision, row.tone)
        self.role.setText(row.role)
        self.current.setText(row.current)
        self.target.setText(
            row.target if row.target != "—" else i18n.text("Not determined")
        )
        self.target.setStyleSheet(
            "color:#4cdeba" if row.tone == "good" else "color:#ffc174"
        )
        self.reason.setText(
            i18n.text("Why this hypothesis?")
            if row.exploratory
            else i18n.text("Why this trial?")
            if row.target != "—"
            else i18n.text("Why wait?")
        )
        self.why.setText(row.why)
        self.tip.setText(row.tip)
        keys = [
            f"{rule}/{axis}"
            for rule, destination in ROUTES.items()
            if destination == (group, row.key)
        ]
        if row.key in ("D", "D Max"):
            keys.append(f"pid.stop/{axis}")
        related = keys.copy()
        keys = [*row.blockers, *keys]
        if self.origin in related:
            keys.insert(0, self.origin)
        self.check = next((k for k in keys if k in self.host.dashboard.checks), None)
        self.diagnostic.setText(
            i18n.text("See priority control")
            if self.check in row.blockers
            else i18n.text("See associated diagnosis")
        )
        self.diagnostic.setVisible(bool(self.check))
