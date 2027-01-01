"""Native session browser. Only the worker accesses the import library."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, QThread, Signal
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from .. import __version__
from ..analysis.witnesses import source
from ..importer import Library
from ..storage.exports import atomic_text
from ..storage.profiles import live_flights, register, rpm_view
from .before_after import BeforeAfter
from .dashboard import Dashboard
from .diagnostics import DiagnosticsPanel
from .events import NAMES, EventsPanel, navigate_stop
from .explorer import Explorer
from .guide import Guide
from .guided_advisor import GuidedAdvisor
from .guided_header import FlightHeader, GuidedHelp
from .guided_settings import GuidedSettings
from .language import LanguageButton
from .multiflight import MultiDialog
from .navigation import GuidedHeading, Sidebar, icon
from .noise import NoisePanel
from .profiles import ProfilesDialog
from .theme import STYLE
from .timeline import Overview
from .tracking import TrackingPanel
from .welcome import Welcome

STATES = {
    "pending": i18n.text("Pending"),
    "reading": i18n.text("Reading"),
    "analyzing": i18n.text("Analysis"),
    "snapshot": i18n.text("Local copy"),
    "decoded": i18n.text("Ready"),
    "partial": i18n.text("With warnings"),
    "error": i18n.text("Error", context="import"),
    "empty": i18n.text("Empty"),
    "duplicate": i18n.text("Duplicate"),
    "cancelled": i18n.text("Cancelled"),
    "completed": i18n.text("Import completed"),
}
NOTES = {
    "incomplete_arming": i18n.text("Unknown arming state in some frames"),
    "missing_setpoint": i18n.text("Incomplete setpoints"),
    "unknown_firmware": i18n.text("Firmware not qualified"),
    "invalid_clock": i18n.text("Invalid clock"),
    "gaps": i18n.text("Time gaps"),
    "unknown_scale": i18n.text("Unknown scale"),
    "damaged_stream": i18n.text("Damaged data stream"),
    "missing_end_marker": i18n.text("Missing log end"),
    "unconfirmed_chirp": i18n.text("CHIRP not confirmed"),
}
REASONS = {
    None: i18n.text("Free Acro"),
    "unknown_state": i18n.text("Unknown state"),
    "disarmed": i18n.text("Disarmed"),
    "failsafe_or_rx": i18n.text("Failsafe or receiver issue"),
    "chirp_requested": i18n.text("CHIRP requested"),
    "ambiguous": i18n.text("Ambiguous mode"),
    "assisted": i18n.text("Assisted mode"),
    "angle": i18n.text("Angle"),
    "horizon": "Horizon",
    "invalid_clock": i18n.text("Invalid clock"),
    "unexpected_sample_rate": i18n.text("Unexpected sample rate"),
}
PARAMETERS = {
    "present": i18n.text("Present"),
    "missing": i18n.text("Absent"),
    "invalid": i18n.text("Invalid"),
    "ambiguous": i18n.text("Ambiguous"),
    "disabled": i18n.text("Off"),
    "unsupported": i18n.text("Not supported"),
    "zero": i18n.text("Zero"),
}


def analysis_priority(session):
    if not session.get("frames"):
        return 0
    if not session["free_flight_ranges"] or not session["capabilities"]["clock_valid"]:
        return 1
    return 2 if session["status"] == "partial" else 3


class ImportThread(QThread):
    progress = Signal(object)

    def __init__(self, cache: Path, paths: list[Path]):
        super().__init__()
        self.cache = cache
        self.paths = paths
        self.result: dict = {}
        self.error = ""

    def run(self):
        try:
            with closing(
                Library(self.cache, cancelled=self.isInterruptionRequested)
            ) as library:
                self.result = library.import_batch(self.paths, self.progress.emit)
        except Exception as exc:  # noqa: BLE001 - surface worker failures to the UI
            self.error = str(exc)


def label(text: str, role: str = "muted") -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(role)
    return widget


def table(*headers: str) -> QTableWidget:
    widget = QTableWidget(0, len(headers))
    widget.setHorizontalHeaderLabels(headers)
    widget.verticalHeader().hide()
    widget.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    widget.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    widget.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    return widget


def fill(widget: QTableWidget, rows: list[tuple]):
    widget.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            text = str(value) if value is not None else "—"
            item = QTableWidgetItem(text)
            item.setToolTip(text)
            widget.setItem(i, j, item)
    widget.scrollToTop()


def write_report(target: Path, report: dict):
    if target.suffix.lower() != ".json":
        raise ValueError(i18n.text("Choose a .json file"))
    with atomic_text(target) as out:
        json.dump(report, out, ensure_ascii=False, indent=2, allow_nan=False)


class Window(QMainWindow):
    loaded = Signal()

    def __init__(self, cache: Path):
        super().__init__()
        self.cache = cache
        self.worker: ImportThread | None = None
        self.report: dict = {}
        self.entries: list[dict] = []
        self.closing = False
        self.setWindowTitle(f"PID Tune · Blackbox · {__version__}")
        self.setWindowIcon(QIcon(str(Path(__file__).with_name("pidtune.ico"))))
        self.setStyleSheet(STYLE)
        self.guided = True
        self.expert_page = None
        screen = self.screen().availableGeometry()
        self.resize(min(1440, screen.width() - 48), min(940, screen.height() - 80))
        self.setMinimumSize(880, 570)
        self.setAcceptDrops(True)
        body = QWidget()
        self.setCentralWidget(body)
        shell = QHBoxLayout(body)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        layout = QVBoxLayout()
        shell.addLayout(layout, 1)
        layout.setContentsMargins(24, 18, 24, 16)
        layout.setSpacing(9)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.flight_header = FlightHeader(self)
        bar.addWidget(self.flight_header, 1)
        self.mode_button = QPushButton()
        self.mode_button.setObjectName("mode")
        self.mode_button.clicked.connect(self.mode_action)
        self.save = QPushButton(i18n.text("Export report"))
        self.save.clicked.connect(self.export)
        self.save.hide()
        self.stop = QPushButton(i18n.text("Cancel"))
        self.stop.clicked.connect(self.cancel)
        self.stop.hide()
        self.open_button = QPushButton(i18n.text("Open flights..."))
        self.open_button.setObjectName("primary")
        self.open_key = QShortcut(QKeySequence.StandardKey.Open, self)
        self.open_key.activated.connect(self.open_button.click)
        self.open_button.clicked.connect(self.choose)
        self.checks = QPushButton(i18n.text("Records…"))
        self.checks.clicked.connect(self.open_checks)
        self.drones = QPushButton(i18n.text("Drones..."))
        self.drones.clicked.connect(self.open_profiles)
        self.multi_dialog = None
        self.compare = QPushButton(i18n.text("Compare..."))
        self.compare.setEnabled(False)
        self.compare.clicked.connect(self.compare_flights)
        for button in (
            self.compare,
            self.checks,
            self.drones,
            self.save,
            self.stop,
            self.open_button,
        ):
            button.setProperty("toolbar", True)
            bar.addWidget(button)
        self.navigation = QPushButton(i18n.text("Shortcuts · F1"))
        self.language = LanguageButton(cache)
        bar.addWidget(self.language)
        bar.addWidget(self.mode_button)
        self.help_button = QPushButton(icon("help"), "")
        self.help_button.setObjectName("learn")
        self.help_button.setAccessibleName(i18n.text("Help on this screen"))
        self.help_button.setToolTip(i18n.text("Help on this screen"))
        self.help_button.clicked.connect(self.mode_action)
        bar.addWidget(self.help_button)
        bar.addWidget(self.navigation)
        layout.addLayout(bar)
        self.preview = label("")
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        self.preview.setWordWrap(True)
        self.preview.hide()
        layout.addWidget(self.preview)
        self.busy = QProgressBar()
        self.busy.setFixedHeight(3)
        self.busy.setRange(0, 0)
        self.busy.hide()
        layout.addWidget(self.busy)
        self.welcome = Welcome(self)
        self.browse = self.welcome.browse
        layout.addWidget(self.welcome, 1)
        self.split = split = QSplitter()
        split.hide()
        layout.addWidget(split, 1)
        self.sessions = QListWidget()
        self.sessions.setMinimumWidth(210)
        split.setChildrenCollapsible(False)
        self.sessions.setAccessibleName(i18n.text("My flights"))
        self.sessions.currentRowChanged.connect(self.select)
        split.addWidget(self.sessions)
        details = QWidget()
        right = QVBoxLayout(details)
        right.setContentsMargins(18, 8, 0, 0)
        right.setSpacing(7)
        self.title = label(i18n.text("Import a flight log"), "title")
        self.subtitle = label(
            i18n.text("Place .BBL or .BFL files here, or use Ctrl+O.")
        )
        self.subtitle.setWordWrap(True)
        self.heading = GuidedHeading(self)
        right.addWidget(self.heading)
        right.addWidget(self.title)
        right.addWidget(self.subtitle)
        self.retry = QPushButton(i18n.text("Choose another log"))
        self.retry.setObjectName("primary")
        self.retry.clicked.connect(self.open_button.click)
        right.addWidget(self.retry, 0, Qt.AlignmentFlag.AlignLeft)
        self.tabs = QTabWidget()
        self.tabs.tabBar().setStyleSheet("QTabBar::tab {padding: 10px 10px;}")
        summary = self.summary = QWidget()
        summary_layout = QVBoxLayout(summary)
        summary_layout.setContentsMargins(0, 0, 0, 0)
        self.statistics = QWidget()
        summary_layout.addWidget(self.statistics)
        section = QVBoxLayout(self.statistics)
        section.setContentsMargins(0, 6, 0, 0)
        section.setSpacing(6)
        cards = QHBoxLayout()
        self.stats = []
        for name in (
            i18n.text("Duration"),
            i18n.text("Sample rate"),
            i18n.text("Frames"),
            "CHIRP",
        ):
            box = QFrame()
            box.setObjectName("card")
            stack = QVBoxLayout(box)
            stack.setContentsMargins(10, 6, 10, 6)
            stack.setSpacing(2)
            stack.addWidget(label(name))
            number = label("—", "brand")
            self.stats.append(number)
            stack.addWidget(number)
            cards.addWidget(box, 1)
        section.addLayout(cards)
        self.coverage = label("", "eyebrow")
        section.addWidget(self.coverage)
        self.overview = Overview()
        self.overview.setFixedHeight(75)
        section.addWidget(self.overview)
        self.settings = QStackedWidget()
        self.raw_settings = table(
            i18n.text("Setting"),
            i18n.text("Raw value"),
            i18n.text("Unit"),
            i18n.text("State"),
        )
        self.settings.addWidget(self.raw_settings)
        self.segments = table(
            i18n.text("Start (frame)"),
            i18n.text("Excluded end"),
            i18n.text("Mode"),
            i18n.text("Selection"),
        )
        self.signals = table(
            i18n.text("Field"),
            i18n.text("Unit"),
            i18n.text("Factor"),
        )
        self.tabs.addTab(summary, i18n.text("Dashboard"))
        self.explorer = Explorer(cache)
        self.explorer.exported.connect(self.export_finished)
        self.overview.selected.connect(self.open_frames)
        self.segments.cellActivated.connect(self.open_segment)
        self.segments.setToolTip(
            i18n.text("Double-click a segment to frame it in Curves")
        )
        self.explorer.plot.changed.connect(self.sync_range)
        self.tabs.addTab(self.explorer, i18n.text("Curves"))
        self.pid = TrackingPanel(self.explorer)
        self.pid.open_explorer.connect(
            lambda: self.tabs.setCurrentWidget(self.explorer)
        )
        self.pid.finished.connect(self.task_finished)
        self.tabs.addTab(self.pid, i18n.text("PID tracking"))
        self.noise = NoisePanel(self.explorer)
        self.noise.open_explorer.connect(
            lambda: self.tabs.setCurrentWidget(self.explorer)
        )
        self.noise.finished.connect(self.task_finished)
        self.tabs.addTab(self.noise, i18n.text("Filters and noise"))
        self.events_panel = EventsPanel(self.explorer)
        self.events_panel.sessions = self.entries
        self.events_panel.select_session.connect(self.select_witness_session)
        self.events_panel.open_explorer.connect(
            lambda: self.tabs.setCurrentWidget(self.explorer)
        )
        self.events_panel.finished.connect(self.task_finished)
        self.tabs.addTab(self.events_panel, i18n.text("Events"))
        self.diagnostics = DiagnosticsPanel(self.explorer)
        self.diagnostics.sessions = self.entries
        self.diagnostics.grid.horizontalHeader().setMinimumSectionSize(112)
        self.diagnostics.open_proof.connect(self.open_check_proof)
        self.diagnostics.select_session.connect(self.select_witness_session)
        self.events_panel.pairs_changed.connect(self.diagnostics.update_witness)
        self.diagnostics.open_explorer.connect(
            lambda: self.tabs.setCurrentWidget(self.explorer)
        )
        self.events_panel.reviewed.connect(self.diagnostics.invalidate)
        self.diagnostics.finished.connect(self.task_finished)
        self.diagnostics.finished.connect(self.update_routes)
        self.tabs.addTab(self.diagnostics, i18n.text("Diagnostics", context="expert"))
        self.tabs.addTab(self.segments, i18n.text("Segments"))
        self.tabs.addTab(self.settings, i18n.text("Settings"))
        self.tabs.addTab(self.signals, i18n.text("Signals"))
        self.before_after = BeforeAfter(self)
        self.events_panel.reviewed.connect(self.before_after.reset)
        self.events_panel.pairs_changed.connect(self.before_after.reset)
        self.diagnostics.pairs_changed.connect(self.before_after.reset)
        self.tabs.addTab(self.before_after, i18n.text("Before / After"))
        self.sidebar = Sidebar(self)
        self.guide_button = self.sidebar.guide
        shell.insertWidget(0, self.sidebar)
        self.dashboard = Dashboard(self)
        self.guided_advisor = GuidedAdvisor(self)
        self.guided_settings = GuidedSettings(self)
        self.settings.addWidget(self.guided_settings)
        diagnostics_layout = self.diagnostics.layout()
        assert diagnostics_layout is not None
        diagnostics_layout.addWidget(self.guided_advisor)
        self.dashboard.finished.connect(self.task_finished)
        self.dashboard.updated.connect(self.heading.refresh)
        summary_layout.addWidget(self.dashboard, 1)
        self.history: list[tuple[int, str]] = []
        self.current_tab = self.tabs.currentIndex()
        self.tabs.currentChanged.connect(self.tab_changed)
        menu = QMenu(self.navigation)
        self.navigation.setMenu(menu)
        self.export_action = menu.addAction(i18n.text("Export the report..."))
        self.export_action.triggered.connect(self.save.click)
        self.html_action = menu.addAction(
            i18n.text("Export the flight record in HTML...")
        )
        self.html_action.triggered.connect(self.export_html)
        self.dashboard.updated.connect(self.update_html_action)
        self.help_key = QShortcut(QKeySequence("F1"), self)
        self.help_key.activated.connect(self.navigation.showMenu)
        self.guide: Guide | None = None
        self.guide_action = menu.addAction(i18n.text("Guide and examples"))
        self.guide_action.setShortcut(QKeySequence("F2"))
        self.guide_action.triggered.connect(self.open_guide)
        self.addAction(self.guide_action)
        menu.addSeparator()
        self.routes = []
        for i in range(6):
            action = menu.addAction(self.tabs.tabText(i))
            action.triggered.connect(
                lambda checked=False, index=i: self.tabs.setCurrentIndex(index)
            )
            self.routes.append(action)
        for name, button in (
            (i18n.text("Tuning Advisor"), self.diagnostics.advisor),
            (i18n.text("Compare"), self.compare),
            (i18n.text("Drones"), self.drones),
        ):
            action = menu.addAction(name)
            if button is self.diagnostics.advisor:
                action.triggered.connect(self.open_advisor)
            else:
                action.triggered.connect(button.click)
            self.routes.append(action)
        for i, action in enumerate(self.routes, 1):
            action.setShortcut(QKeySequence(f"Alt+{i}"))
            self.addAction(action)
        menu.addSeparator()
        self.back = menu.addAction(i18n.text("Return"))
        self.back.setShortcut(QKeySequence("Alt+Left"))
        self.back.triggered.connect(self.go_back)
        self.addAction(self.back)
        self.steps = []
        for step, name, key in (
            (-1, i18n.text("Previous event"), "Shift+F3"),
            (1, i18n.text("Next event"), "F3"),
        ):
            action = menu.addAction(name)
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(
                lambda checked=False, step=step: self.events_panel.move(step)
            )
            self.addAction(action)
            self.steps.append(action)
        menu.aboutToShow.connect(self.update_routes)
        self.events_panel.grid.currentCellChanged.connect(self.update_routes)
        self.events_panel.grid.currentCellChanged.connect(self.sync_range)
        self.context = label("")
        self.context.setTextFormat(Qt.TextFormat.PlainText)
        self.context.setWordWrap(True)
        self.context.hide()
        right.addWidget(self.context)
        right.addWidget(self.tabs)
        self.tabs.hide()
        self.notes = label("")
        self.notes.setWordWrap(True)
        right.addWidget(self.notes)
        self.space = QWidget()
        right.addWidget(self.space, 1)
        split.addWidget(details)
        split.setSizes([280, 800])
        split.setStretchFactor(1, 1)
        self.position_warning = label(
            i18n.text("Unrecorded position · stored in memory until next test")
        )
        self.position_warning.hide()
        self.explorer.positions_pending.connect(self.position_warning.setVisible)
        layout.addWidget(self.position_warning)
        self.status = label(i18n.text("Local analysis · BBL / BFL"))
        layout.addWidget(self.status)
        self.set_guided(True)
        self.update_routes()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.sidebar.adapt(event.size().width())

    def set_guided(self, guided):
        self.guided = guided
        if guided:
            self.dashboard.schedule()
        self.sidebar.setVisible(guided)
        self.flight_header.setVisible(guided)
        self.help_button.setVisible(guided)
        self.mode_button.setIcon(icon("book", "#8fbeff") if guided else QIcon())
        self.sessions.setVisible(not guided)
        self.tabs.tabBar().setVisible(not guided)
        self.statistics.setVisible(not guided)
        self.dashboard.expert.setVisible(not guided)
        self.dashboard.health.setVisible(guided)
        self.guided_advisor.setVisible(guided)
        self.settings.setCurrentWidget(
            self.guided_settings if guided else self.raw_settings
        )
        self.diagnostics.expert.setVisible(not guided)
        rows = self.dashboard.grid.verticalHeader()
        rows.setMinimumSectionSize(28)
        rows.setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
            if guided
            else QHeaderView.ResizeMode.Interactive
        )
        for button in (self.drones, self.compare, self.checks, self.open_button):
            button.setVisible(not guided)
        self.mode_button.setText(
            i18n.text("Guided mode") if guided else i18n.text("Back to the guided mode")
        )
        self.mode_button.setToolTip(
            i18n.text("Discover Guided Mode")
            if guided
            else i18n.text("Back to the guided mode")
        )
        if guided and self.tabs.currentWidget() not in self.sidebar.links:
            self.expert_page = self.tabs.currentWidget()
            self.tabs.setCurrentWidget(self.summary)
        elif not guided and self.expert_page is not None:
            page, self.expert_page = self.expert_page, None
            if self.tabs.currentWidget() is self.summary:
                self.tabs.setCurrentWidget(page)
        self.refresh_shell()

    def refresh_shell(self):
        session = self.explorer.session
        active = bool(session)
        self.sidebar.refresh()
        self.dashboard.health.sync_actions()
        self.guided_advisor.proofs.setEnabled(
            "advisor" in self.dashboard.results and not self.diagnostics.worker
        )
        self.heading.setVisible(self.guided and active)
        self.heading.refresh()
        self.title.setVisible(not self.guided or not active)
        self.subtitle.setVisible(not self.guided or not active)
        self.retry.setVisible(not active)
        self.retry.setEnabled(self.open_button.isEnabled())
        self.context.setVisible(active and not self.guided)
        self.before_after.checks.setEnabled(self.checks.isEnabled())
        self.before_after.compare.setEnabled(self.compare.isEnabled())
        self.flight_header.refresh()
        self.save.setVisible(not self.guided and bool(self.report))
        self.export_action.setEnabled(bool(self.report) and self.save.isEnabled())
        self.update_html_action()

    def mode_action(self):
        if self.guided:
            dialog = GuidedHelp(self)
            dialog.exec()
            dialog.deleteLater()
        else:
            self.set_guided(True)

    def guided_check(self, key=None):
        self.tabs.setCurrentWidget(self.diagnostics)
        if key:
            self.guided_advisor.focus(key)

    def open_advisor(self):
        if not self.diagnostics.advisor.isEnabled():
            return
        selected = self.tabs.currentWidget() is self.explorer
        self.diagnostics.show_advisor(
            selected=selected,
            prepared=None if selected else self.dashboard.results.get("advisor"),
        )
        self.dashboard.draw()

    def open_guide(self):
        if self.guide is None:
            self.guide = Guide(self)
            self.guide.running.connect(
                lambda active: self.navigation.setText(
                    i18n.text("Evidence · F8")
                    if active
                    else i18n.text("Shortcuts · F1")
                )
            )
        self.guide.show()
        self.guide.raise_()
        self.guide.activateWindow()

    def update_routes(self):
        self.refresh_shell()
        active = bool(self.explorer.session)
        for action in self.routes[:7]:
            action.setEnabled(active)
        self.routes[6].setEnabled(active and self.diagnostics.advisor.isEnabled())
        self.routes[7].setEnabled(self.compare.isEnabled())
        self.routes[8].setEnabled(self.drones.isEnabled())
        self.back.setEnabled(bool(self.history))
        grid = self.events_panel.grid
        for action, step in zip(self.steps, (-1, 1), strict=True):
            action.setEnabled(
                active
                and self.tabs.currentWidget() is self.events_panel
                and 0 <= grid.currentRow() + step < grid.rowCount()
            )

    def tab_changed(self, index):
        if self.explorer.session and self.current_tab != index:
            ref = (
                self.explorer.reference()
                if self.tabs.widget(self.current_tab) is self.explorer
                else ""
            )
            self.history.append((self.current_tab, ref))
            del self.history[:-32]
        self.current_tab = index
        if self.guided and self.tabs.currentWidget() not in self.sidebar.links:
            self.set_guided(False)
        self.update_routes()
        self.sync_range()

    def go_back(self):
        if self.history:
            self.current_tab, ref = self.history.pop()
            self.tabs.setCurrentIndex(self.current_tab)
            if ref and ref != self.explorer.reference():
                self.explorer.restore(ref)

    def open_checks(self, *, session=None, axis=0, rule="pid.stop"):
        from .checks import open_checks

        s = session or self.explorer.session
        target = open_checks(
            self,
            self.cache,
            self.entries,
            (s.get("sha256"), s.get("offset")),
            axis,
            rule,
        )
        if target:
            self.open_check_proof(target)

    def open_check_proof(self, target):
        key, reference = target
        for session in self.entries:
            if (session.get("sha256"), session.get("offset")) == key:
                self.select_witness_session(session)
                self.tabs.setCurrentWidget(self.explorer)
                self.explorer.restore(reference)
                return

    def compare_flights(self):
        sessions = [s for s in self.entries if s.get("frames")]
        try:
            flights = live_flights(self.cache, sessions)
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.setText(
                i18n.text("Library not available · {0}").format(f"{exc}")
            )
            return
        active = next(
            (i for i, s in enumerate(sessions) if s is self.explorer.session), 0
        )
        if self.multi_dialog is None:
            self.multi_dialog = MultiDialog(self, self.cache, flights, active)
            self.multi_dialog.pairs_changed.connect(self.diagnostics.update_witness)
            self.multi_dialog.pairs_changed.connect(self.dashboard.invalidate)
            self.multi_dialog.pairs_changed.connect(self.before_after.reset)
            self.multi_dialog.open_proof.connect(self.open_check_proof)
            self.multi_dialog.open_stop.connect(self.open_compared_stop)
        else:
            self.multi_dialog.refresh_profiles(flights)
        self.multi_dialog.exec()

    def open_compared_stop(self, stop):
        for session in self.entries:
            if (session.get("sha256"), session.get("offset")) == stop.source:
                navigate_stop(self.events_panel, session, stop)
                return

    def open_profiles(self):
        try:
            dialog = ProfilesDialog(self, self.cache, self.explorer.session)
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.status.setText(
                i18n.text("Library not available · {0}").format(f"{exc}")
            )
            return
        dialog.exec()
        dialog.deleteLater()
        ex = self.explorer
        if not ex.session:
            return
        try:
            view = rpm_view(self.cache, ex.session)
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.status.setText(
                i18n.text("Library not available · {0}").format(f"{exc}")
            )
            return
        self.before_after.bind()
        self.dashboard.profile()
        self.flight_header.refresh()
        self.dashboard.draw()
        if (view.get("rpm_poles"), view.get("rpm_origin")) != (
            ex.rpm_session.get("rpm_poles"),
            ex.rpm_session.get("rpm_origin"),
        ):
            ex.rpm_session = view
            if any("motorHz[" in name for name in ex.selection()):
                ex.refresh()
            self.noise.refresh_rpm()
            self.diagnostics.poles_changed()
            self.dashboard.invalidate()

    def choose(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            i18n.text("Open flights"),
            "",
            i18n.text("Blackbox (*.bbl *.BBL *.bfl *.BFL);;All files (*)"),
        )
        if paths:
            self.load([Path(p) for p in paths])

    def _dropped_files(self, event) -> list[Path]:
        if self.worker or not event.possibleActions() & Qt.DropAction.CopyAction:
            return []
        return [
            Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()
        ]

    def dragEnterEvent(self, event):
        if self._dropped_files(event):
            self.welcome.highlight(True)
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dragLeaveEvent(self, event):
        self.welcome.highlight(False)
        event.accept()

    def dropEvent(self, event):
        self.welcome.highlight(False)
        if paths := self._dropped_files(event):
            # Never signal a move to the file manager, even with Shift held.
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.load(paths)

    def load(self, paths: list[Path]):
        if self.worker or not paths:
            return
        self.open_button.setEnabled(False)
        self.before_after.reset()
        self.checks.setEnabled(False)
        self.drones.setEnabled(False)
        self.compare.setEnabled(False)
        self.welcome.importing(paths)
        self.save.setEnabled(False)
        self.stop.setEnabled(True)
        self.stop.show()
        self.busy.show()
        self.update_routes()
        self.worker = ImportThread(self.cache, paths)
        self.worker.progress.connect(self.progress)
        self.worker.finished.connect(self.finish)
        self.worker.start()

    def progress(self, event: dict):
        if self.worker and not self.worker.isInterruptionRequested():
            if event.get("header"):
                self.preview.setText(
                    f"{event['file']} · {i18n.text('Session')} {event['session']} · {event['header']}"
                )
                self.preview.show()
            elif event["status"] == "snapshot":
                self.preview.hide()
            self.status.setText(
                f"{event['index']} / {len(self.worker.paths)}    ·    {event['file']}    ·    {STATES[event['status']]}"
            )

            if self.welcome.isVisible():
                self.welcome.hint.setText(self.status.text())

    def cancel(self):
        if self.worker:
            self.worker.requestInterruption()
            self.stop.setEnabled(False)
            self.status.setText(i18n.text("Cancellation in progress..."))
            self.welcome.headline.setText(i18n.text("Cancellation in progress..."))

    def export_finished(self):
        if not self.explorer.isVisible():
            self.status.setText(self.explorer.message.text())
        self.task_finished()

    def task_finished(self):
        if self.closing:
            self.close()

    def closeEvent(self, event):
        self.dashboard.cancel()
        if self.before_after.worker:
            self.before_after.worker.requestInterruption()
        if (
            self.before_after.worker
            or self.dashboard.worker
            or self.worker
            or self.explorer.writer
            or self.pid.worker
            or self.noise.worker
            or self.diagnostics.worker
            or self.events_panel.worker
        ):
            if self.diagnostics.worker:
                self.diagnostics.worker.requestInterruption()
            if self.events_panel.worker:
                self.events_panel.worker.requestInterruption()
            if self.noise.worker:
                self.noise.worker.requestInterruption()
            if self.pid.worker:
                self.pid.worker.requestInterruption()
            if self.explorer.writer:
                self.explorer.writer.requestInterruption()
            self.closing = True
            self.cancel()
            event.ignore()
        else:
            if (
                not self.explorer.remember()
                and QMessageBox.warning(
                    self,
                    i18n.text("Unrecorded positions"),
                    i18n.text(
                        "Can’t write explore.ini. Leave and lose the last positions?"
                    ),
                    QMessageBox.StandardButton.Discard
                    | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel,
                )
                != QMessageBox.StandardButton.Discard
            ):
                self.closing = False
                event.ignore()
                return
            if self.guide is not None:
                self.guide.shutdown()
            event.accept()

    def open_frames(self, first: int, stop: int):
        self.tabs.setCurrentWidget(self.explorer)
        self.explorer.show_frames(first, stop)

    def open_segment(self, row: int, column: int):
        segment = self.explorer.session["flight_segments"][row]
        self.open_frames(segment["start"], segment["end"])

    def sync_range(self):
        s = self.explorer.session
        self.context.setVisible(bool(s) and not self.guided)
        if s:
            plot = self.explorer.plot
            span = i18n.text("Whole flight")
            if plot.traces:
                if plot.traces.by_time:
                    origin = int(plot.traces.x[0])
                    span = i18n.text("{0} at {1} s").format(
                        f"{(plot.start - origin) / 1000000.0:.3f}",
                        f"{(plot.end - origin) / 1000000.0:.3f}",
                    )
                else:
                    span = i18n.text("Frames {0} to {1}").format(
                        f"{plot.start}", f"{plot.end - 1}"
                    )
            view = i18n.text("Curves · {0} · {1}").format(
                f"{self.explorer.axis.currentText()}", f"{span}"
            )
            row = self.events_panel.grid.currentRow()
            if self.tabs.currentWidget() is self.events_panel and 0 <= row < len(
                self.events_panel.rows
            ):
                event = self.events_panel.rows[row]
                view = i18n.text("Event · {0} · {1} s").format(
                    f"{NAMES[event.axis]}",
                    f"{(event.at_us - s['first_us']) / 1000000.0:.6f}",
                )
            self.context.setText(
                f"{s['file']} · {i18n.text('Session')} {s['index']} · {view}"
            )
        self.overview.selection = self.explorer.strip.selection
        self.overview.update()

    def finish(self):
        worker = self.worker
        assert worker is not None
        self.worker = None
        worker.deleteLater()
        self.busy.hide()
        self.preview.hide()
        self.stop.hide()
        self.open_button.setEnabled(True)
        self.checks.setEnabled(True)
        self.drones.setEnabled(True)
        self.welcome.ready(worker.error)
        if self.closing:
            self.close()
            return
        if worker.error:
            self.status.setText(worker.error)
        else:
            self.welcome.hide()
            self.split.show()
            self.report = worker.result
            incoming = [
                {**session, "file": file["file"], "sha256": file.get("sha256")}
                for file in self.report["files"]
                for session in file.get("sessions") or [file]
            ]
            self.merge_sessions(incoming)
            if self.guided:
                self.tabs.setCurrentWidget(self.summary)
                self.history.clear()
            count = len(self.report["files"])
            usable = sum(bool(entry.get("frames")) for entry in incoming)
            discarded = len(incoming) - usable
            summary = (
                i18n.text("Partial import")
                if usable and self.report["status"] == "error"
                else STATES[self.report["status"]]
            )
            message = i18n.text("{0}   ·   {1} {2}   ·   {3} {4} with data").format(
                f"{summary}",
                f"{count}",
                i18n.counted(count, "file", "files"),
                f"{usable}",
                i18n.counted(usable, "session", "sessions"),
            )
            if discarded:
                message += i18n.text("   ·   {0} without data").format(f"{discarded}")
            if len(self.entries) > 1:
                message += (
                    i18n.text("   · Details in My Flights")
                    if self.guided
                    else i18n.text("   · See the list of sessions")
                )
            self.status.setText(message)
            try:
                register(self.cache, incoming)
            except (ValueError, OSError, sqlite3.Error) as exc:
                self.status.setText(
                    i18n.text("Import retained · library unavailable · {0}").format(
                        f"{exc}"
                    )
                )
        if self.multi_dialog:
            self.multi_dialog.deleteLater()
            self.multi_dialog = None
        self.compare.setEnabled(sum(bool(s.get("frames")) for s in self.entries) >= 2)
        self.save.setEnabled(bool(self.report))
        self.update_routes()
        self.before_after.reset()
        self.loaded.emit()

    def merge_sessions(self, incoming: list[dict]):
        """Keep open flights and refresh reimports by file content and session offset."""
        refreshed = {source(s) for s in incoming if s.get("frames")}
        active = self.explorer.session
        retained = [
            s for s in self.entries if s.get("frames") and source(s) not in refreshed
        ]
        # Events and diagnostics share this list. Error rows describe only the last batch.
        self.sessions.clear()
        self.entries[:] = retained + incoming
        for s in self.entries:
            name = s["file"]
            if "offset" in s:
                name += f"   ·   {s['index']}"
            suffix = i18n.text("   · Cache") if s.get("cached") else ""
            self.sessions.addItem(f"{name}\n{STATES[s['status']]}{suffix}")

        if retained and not refreshed:
            selected = next((i for i, s in enumerate(retained) if s is active), 0)
        else:
            selected = len(retained) + max(
                range(len(incoming)),
                key=lambda i: (
                    analysis_priority(incoming[i])
                    if self.guided
                    else bool(incoming[i].get("frames"))
                ),
            )
        with QSignalBlocker(self.sessions):
            self.sessions.setCurrentRow(selected)
        self.select(selected, previous=active if refreshed else None)

    def select_witness_session(self, session):
        for index, item in enumerate(self.entries):
            if item is session:
                self.sessions.setCurrentRow(index)
                break

    def select(self, index: int, *, previous=None):
        if index < 0:
            return
        self.history.clear()
        self.expert_page = None
        s = self.entries[index]
        valid = bool(s.get("frames"))
        self.overview.selection = None
        self.overview.drag = None
        self.explorer.bind(s if valid else {})
        self.before_after.bind(previous)
        self.pid.bind()
        self.events_panel.bind()
        self.diagnostics.bind()
        self.noise.bind()
        self.dashboard.invalidate()
        self.tabs.setVisible(valid)
        self.update_routes()
        self.sync_range()
        self.space.setVisible(not valid)
        self.notes.clear()
        if not valid:
            self.title.setText(STATES[s["status"]])
            self.subtitle.setText(
                (
                    i18n.text("Choose a Blackbox file in BBL or BFL format.")
                    if s.get("error") == "expected .BBL or .BFL"
                    else s.get("error", "")
                )
                or (
                    (i18n.text("Same as file {0}").format(f"{s['duplicate_of']}"))
                    if "duplicate_of" in s
                    else i18n.text("No frame available.")
                )
            )
            return
        self.title.setText(
            s.get("craft") or self.sessions.item(index).text().splitlines()[0]
        )
        self.subtitle.setText(
            "   ·   ".join(
                filter(
                    None, [s.get("firmware"), s.get("board"), s.get("start_datetime")]
                )
            )
        )
        duration = s["duration_s"]
        hz = s["measured_hz"]
        values = [
            (i18n.decimal(f"{duration:.1f} s")) if duration is not None else "—",
            f"{hz:.0f} Hz" if hz else "—",
            f"{s['frames']:,}".replace(",", " "),
            len(s["chirp"]) if s["chirp"] is not None else "—",
        ]
        for widget, value in zip(self.stats, values, strict=True):
            widget.setText(str(value))
        share = i18n.decimal(f"{100 * s['free_flight_frames'] / s['frames']:.1f}")
        gaps = len(s["interruptions"])
        self.coverage.setText(
            i18n.text("FREE FLIGHT    {0} % of frames ·    {1} {2}").format(
                f"{share}",
                f"{gaps}",
                i18n.counted(gaps, "interruption", "interruptions"),
            )
        )
        self.overview.session = s
        self.overview.update()
        fill(
            self.raw_settings,
            [
                (v.get("native_source", k), v["raw"], v["unit"], PARAMETERS[v["state"]])
                for k, v in s["parameters"].items()
                if not v.get("derived_from")
            ],
        )
        fill(
            self.signals,
            [(k, v["unit"], v["raw_scale"]) for k, v in s["fields"].items()],
        )
        fill(
            self.segments,
            [
                (
                    seg["start"],
                    seg["end"],
                    seg["mode"].capitalize(),
                    i18n.text("CHIRP confirmed")
                    if seg["chirp_confirmed"]
                    else REASONS.get(seg["excluded"], seg["excluded"]),
                )
                for seg in s["flight_segments"]
            ],
        )
        self.notes.setText("   ·   ".join(NOTES.get(w, w) for w in s["warnings"]))

    def update_html_action(self):
        self.html_action.setEnabled(
            bool(self.explorer.session)
            and self.open_button.isEnabled()
            and not self.dashboard.pending
            and not self.dashboard.worker
        )

    def export_html(self):
        from .pilot_report import render, write_html

        try:
            document = render(self)
            path, _ = QFileDialog.getSaveFileName(
                self,
                i18n.text("Export flight record"),
                i18n.text("flight-report.html"),
                "HTML (*.html *.htm)",
            )
            if path:
                write_html(Path(path), document)
                self.status.setText(i18n.text("HTML report saved · ") + Path(path).name)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, i18n.text("Export failed"), str(exc))

    def export(self):
        report = self.report
        path, _ = QFileDialog.getSaveFileName(
            self,
            i18n.text("Export report"),
            i18n.text("report.json"),
            "JSON (*.json)",
        )
        if path:
            try:
                write_report(Path(path), report)
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, i18n.text("Export failed"), str(exc))
