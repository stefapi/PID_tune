"""Guided A/B comparison of two distinct sessions from the open flights."""

import sqlite3

from PySide6.QtCore import QSignalBlocker, QThread
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..analysis.before_after import GRID, compare
from ..analysis.configuration import settings
from ..analysis.witnesses import source
from ..storage.profiles import live_flights
from .configuration import ConfigurationDialog
from .flight_plan import comparison_plan, show_plan
from .health import badge, card
from .navigation import caption
from .series import COLORS, Series
from .setting_rows import advanced, filters, gains
from .stop_plot import StopPlot
from .sweeps import SweepDialog
from .views import write_settings
from .welcome import paragraph
from .witnesses import AXIS_NAMES

ERRORS = (ValueError, KeyError, OSError, sqlite3.Error)
METRICS = (
    (i18n.text("Median rebound"), " %"),
    (i18n.text("Stabilization"), " ms"),
    (i18n.text("Tracking error"), " °/s"),
    (i18n.text("D-term noise", context="before_after"), ""),
)
HELP = (
    i18n.text("Peak reverse rotation rate as a percentage of the peak setpoint."),
    i18n.text(
        "Return to ±20 °/s for at least 40 ms. Unavailable if a stop remains unstable."
    ),
    i18n.text(
        "Root mean square error over the first 150 ms after returning to neutral."
    ),
    i18n.text(
        "Raw RMS from 100 to 400 Hz, measured from −100 to +150 ms. This metric does not measure temperature."
    ),
)


class Worker(QThread):
    def __init__(self, cache, sessions, axis, confirmed):
        super().__init__()
        self.discarded = False
        self.args = cache, sessions, axis, confirmed
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = compare(*self.args, cancelled=self.isInterruptionRequested)
        except InterruptedError:
            pass
        except ERRORS as exc:
            self.error = str(exc)


def number(value):
    return i18n.decimal(f"{value:.2f}".rstrip("0").rstrip("."))


class Tile(QFrame):
    def __init__(self, index):
        super().__init__()
        self.setObjectName("stepCard")
        self.setToolTip(HELP[index])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 13, 15, 13)
        title, self.unit = METRICS[index]
        layout.addWidget(caption(title, "muted"))
        line = QHBoxLayout()
        self.value = caption("—", "title")
        self.delta = caption("", "healthTag")
        line.addWidget(self.value, 1)
        line.addWidget(self.delta)
        layout.addLayout(line)
        self.previous = caption("", "muted")
        layout.addWidget(self.previous)

    def display(self, a=None, b=None):
        self.value.setText("—" if b is None else number(b) + self.unit)
        self.previous.setText(
            i18n.text("Before   ") + ("—" if a is None else number(a) + self.unit)
        )
        if a is None or b is None or not a:
            badge(self.delta, "—", "neutral")
        else:
            pct = round(100 * (b - a) / a)
            badge(
                self.delta,
                f"{pct:+d} %" if pct else "0 %",
                "good" if pct < 0 else "warn" if pct else "neutral",
            )


class BeforeAfter(QScrollArea):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.worker = None
        self.result = None
        self.flights = []
        self.tracked = (0, "D")
        self.scopes = []
        self.saved = set()
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        body = QWidget()
        self.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 6, 6, 6)
        layout.setSpacing(14)
        strip = QFrame()
        strip.setObjectName("stepCard")
        layout.addWidget(strip)
        self.selector = QHBoxLayout(strip)
        self.selector.setContentsMargins(16, 14, 16, 14)
        row = QHBoxLayout()
        self.selector.addLayout(row, 1)
        self.a, self.b = QComboBox(), QComboBox()
        self.summaries = []
        for picker, letter, title, tone in (
            (self.a, "A", i18n.text("Before"), "warn"),
            (self.b, "B", i18n.text("After"), "good"),
        ):
            if picker is self.b:
                row.addWidget(caption("→", "cardTitle"))
            tag = caption("", "healthTag")
            badge(tag, letter, tone)
            row.addWidget(tag)
            picker.setAccessibleName(title)
            picker.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            picker.setMinimumContentsLength(8)
            column = QVBoxLayout()
            row.addLayout(column, 2)
            column.addWidget(picker)
            summary = caption("", "muted")
            summary.setWordWrap(True)
            self.summaries.append(summary)
            column.addWidget(summary)
            picker.currentIndexChanged.connect(self.changed)
        self.changes = QPushButton()
        self.changes.clicked.connect(self.details)
        self.selector.addWidget(self.changes)
        reference = QHBoxLayout()
        self.reference = caption("", "muted")
        self.reference.setWordWrap(True)
        reference.addWidget(self.reference, 1)
        self.forget = QPushButton(i18n.text("Forget the reference"))
        self.forget.setObjectName("learn")
        self.forget.clicked.connect(self.clear_reference)
        reference.addWidget(self.forget)
        self.reference.hide()
        self.forget.hide()
        layout.addLayout(reference)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.axis = QComboBox()
        self.axis.setAccessibleName(i18n.text("Comparison axis"))
        for key, label in AXIS_NAMES.items():
            self.axis.addItem(label, key)
        self.axis.currentIndexChanged.connect(self.reset)
        controls.addWidget(self.axis)
        self.confirm = QCheckBox(i18n.text("I confirm the same drone"))
        self.confirm.toggled.connect(self.reset)
        controls.addWidget(self.confirm)
        controls.addStretch()
        self.run = QPushButton(i18n.text("Compare A and B"))
        self.run.setObjectName("primary")
        self.run.clicked.connect(self.start)
        controls.addWidget(self.run)
        self.compare = QPushButton(i18n.text("Advanced mode..."))
        self.compare.clicked.connect(host.compare.click)
        controls.addWidget(self.compare)
        self.sweeps = QPushButton(i18n.text("Tuning sweeps"))
        self.sweeps.clicked.connect(self.open_sweeps)
        self.sweeps.setEnabled(False)
        layout.addWidget(self.sweeps)
        self.grid = QGridLayout()
        self.grid.setSpacing(12)
        layout.addLayout(self.grid)
        self.tiles = [Tile(i) for i in range(4)]
        self.columns = QHBoxLayout()
        self.columns.setSpacing(16)
        layout.addLayout(self.columns, 1)
        left = card(
            self.columns,
            i18n.text("Response of both flights"),
            5,
        )
        legend = QHBoxLayout()
        for text, color in zip(
            (
                i18n.text("A · Before"),
                i18n.text("B · After"),
            ),
            COLORS[1::-1],
            strict=True,
        ):
            tag = caption(text, "entryTitle")
            tag.setStyleSheet(f"color:{color}")
            legend.addWidget(tag)
        legend.addStretch()
        left.addLayout(legend)
        self.plot = StopPlot()
        legend.addWidget(self.plot.zoom)
        self.pair = QComboBox()
        self.pair.setAccessibleName(i18n.text("Median curves or pair of stops"))
        self.pair.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.pair.currentIndexChanged.connect(self.draw_pair)
        self.pair.hide()
        left.addWidget(self.pair)
        self.plot.setMinimumHeight(216)
        left.addWidget(self.plot, 1)
        left.addWidget(
            caption(
                i18n.text("Time since return to neutral (ms)"),
                "muted",
            )
        )
        right = card(self.columns, "", 3)
        right.setSpacing(12)
        self.title = right.itemAt(0).widget()
        self.title.setWordWrap(True)
        self.note = paragraph("")
        right.addWidget(self.note)
        self.warning = paragraph("")
        self.warning.setStyleSheet("color:#ffc174")
        right.addWidget(self.warning)
        right.addStretch()
        self.checks = QPushButton(i18n.text("Prepare a control flight →"))
        self.checks.setObjectName("primary")
        self.checks.clicked.connect(self.prepare)
        right.addWidget(self.checks)
        self.arrange()

    def arrange(self):
        compact = self.viewport().width() < 930
        self.selector.setDirection(
            QBoxLayout.Direction.TopToBottom
            if compact
            else QBoxLayout.Direction.LeftToRight
        )
        self.columns.setDirection(
            QBoxLayout.Direction.TopToBottom
            if compact
            else QBoxLayout.Direction.LeftToRight
        )
        n = 2 if compact else 4
        for i, tile in enumerate(self.tiles):
            self.grid.addWidget(tile, i // n, i % n)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def from_settings(self, *, use_active=False, reference=None):
        view = self.host.guided_settings
        if view.grid.currentRow() < 0:
            return
        self.tracked = (
            view.groups.currentIndex(),
            view.rows[view.grid.currentRow()].key,
        )
        with QSignalBlocker(self.axis):
            self.axis.setCurrentIndex(self.axis.findData(view.axis.currentData()))
        if use_active or reference is not None:
            index = next(
                i
                for i, s in enumerate(self.flights)
                if source(s) == source(view.session)
            )
            with QSignalBlocker(self.a), QSignalBlocker(self.b):
                if reference is not None:
                    self.a.setCurrentIndex(reference)
                    self.b.setCurrentIndex(index)
                else:
                    previous = self.a.currentIndex()
                    self.a.setCurrentIndex(index)
                    if self.b.currentIndex() == index:
                        self.b.setCurrentIndex(previous if previous != index else -1)
            self.changed()
        else:
            self.reset()
        self.host.tabs.setCurrentWidget(self)

    def tracked_value(self, flight):
        group, key = self.tracked
        rows = (gains, filters, advanced)[group](flight, {}, self.axis.currentData())
        row = next(r for r in rows if r.key == key)
        return f"{row.label} · {row.current}"

    def identity(self, index):
        sha, offset = source(self.flights[index])
        return f"{sha}:{offset}"

    def load_references(self):
        self.saved.clear()
        try:
            flights = (
                live_flights(self.host.cache, self.flights) if self.flights else []
            )
        except ERRORS:
            self.scopes = []
            return
        self.scopes = [
            f"comparison/reference/{f.uid or 'unconfirmed'}" for f in flights
        ]
        for i, scope in enumerate(self.scopes):
            if self.host.explorer.settings.value(scope, "") == self.identity(i):
                self.saved.add(i)

    def bind(self, previous=None):
        self.tracked = (0, "D")
        s = self.host.explorer.session
        unique = {source(f): f for f in self.host.entries if f.get("frames")}
        self.flights = list(unique.values())
        self.sweeps.setEnabled(len(self.flights) >= 2)
        index = list(unique).index(source(s)) if s else -1
        self.load_references()
        candidates = []
        if index >= 0 and self.scopes:
            scope = self.scopes[index]
            candidates = [
                i
                for i, f in enumerate(self.flights)
                if i != index
                and self.scopes[i] == scope
                and (
                    not scope.endswith("/unconfirmed")
                    or (s.get("craft") and f.get("craft") == s["craft"])
                )
            ]
        # On successive imports keep the preceding compatible flight on the A side.
        prior = next((i for i in candidates if self.flights[i] is previous), index)
        reference = next((i for i in candidates if i in self.saved), prior)
        other = index if reference != index else next(iter(candidates), -1)
        with QSignalBlocker(self.a), QSignalBlocker(self.b):
            for picker in (self.a, self.b):
                picker.clear()
                for f in self.flights:
                    picker.addItem(f"{f['file']} · {f['index']}")
            self.a.setCurrentIndex(reference)
            self.b.setPlaceholderText(i18n.text("Choose Flight B"))
            self.b.setCurrentIndex(other)
        self.changed()

    def show_reference(self, message=""):
        saved = self.a.currentIndex() in self.saved
        self.forget.setVisible(saved)
        self.reference.setVisible(saved or bool(message))
        self.reference.setText(
            message or i18n.text("Reference Memorized on this computer.")
        )

    def store_reference(self, index, value):
        if not self.scopes or index < 0:
            return False
        if not write_settings(self.host.explorer.settings, {self.scopes[index]: value}):
            return False
        self.load_references()
        return True

    def clear_reference(self):
        if self.store_reference(self.a.currentIndex(), ""):
            self.show_reference()
        else:
            self.show_reference(
                i18n.text("Could not forget this reference. Check the data folder.")
            )

    def selected(self):
        return [
            self.flights[p.currentIndex()]
            for p in (self.a, self.b)
            if p.currentIndex() >= 0
        ]

    def changed(self):
        with QSignalBlocker(self.confirm):
            self.confirm.setChecked(False)
        self.reset()

    def open_sweeps(self):
        dialog = SweepDialog(self, self.host.cache, self.flights)
        dialog.exec()
        dialog.deleteLater()

    def details(self):
        dialog = ConfigurationDialog(self, self.profiles, self.profiles[0])
        dialog.exec()
        dialog.deleteLater()

    def hint(self):
        if not self.result:
            return i18n.text(
                "Compare flights from the same drone under similar conditions."
            )
        n = self.result.count
        suffix = i18n.counted(n, "comparable stop", "comparable stops")
        return i18n.text("{0} · {1} {2} per flight").format(
            f"{self.axis.currentText()}", f"{n}", f"{suffix}"
        )

    def reset(self):
        if self.worker:
            self.worker.discarded = True
            self.worker.requestInterruption()
        for picker, label, title in zip(
            (self.a, self.b),
            self.summaries,
            (i18n.text("Before"), i18n.text("After")),
            strict=True,
        ):
            label.setText(title)
            picker.setToolTip(picker.currentText())
            if picker.currentIndex() >= 0:
                flight = self.flights[picker.currentIndex()]
                minutes, seconds = divmod(round(flight.get("duration_s") or 0), 60)
                craft = flight.get("craft") or i18n.text("Unknown drone")
                label.setText(
                    f"{title} · {craft} · {minutes} min {seconds:02d} s\n{self.tracked_value(flight)}"
                )
        self.show_reference()
        self.change_count = 0
        self.profiles = []
        self.changes.hide()
        self.result = None
        for tile in self.tiles:
            tile.display()
        self.pair.clear()
        self.pair.hide()
        self.plot.display(
            [],
            (),
            "",
            i18n.text("Waiting for two comparable flights"),
        )
        self.changes.setText("")
        self.changes.setToolTip("")
        self.warning.clear()
        self.confirm.hide()
        self.run.setEnabled(False)
        self.host.heading.refresh()
        self.title.setText(i18n.text("Preparing a reference"))
        sessions = self.selected()
        if len(self.flights) < 2:
            self.note.setText(
                i18n.text(
                    "Save flight A as a reference. Add flight B with Ctrl+O to compare them."
                )
            )
            return
        if len(sessions) != 2 or self.a.currentIndex() == self.b.currentIndex():
            self.note.setText(
                i18n.text("Choose two separate sessions from the same drone.")
            )
            return
        try:
            a, b = live_flights(self.host.cache, sessions)
        except ERRORS as exc:
            self.note.setText(str(exc))
            return
        if a.uid and b.uid and a.uid != b.uid:
            self.note.setText(
                i18n.text("Different profiles. Check the associations in My drones.")
            )
            return
        self.profiles = [a, b]
        self.changes.show()
        changes = [
            r
            for r in settings(*sessions)
            if r.status == "changed" and r.group != "logging"
        ]
        details = [f"{r.key}   {r.a.value} → {r.b.value}" for r in changes]
        self.changes.setText(
            i18n.text("1 deviation detected ›")
            if len(details) == 1
            else (i18n.text("{0} deviations detected ›").format(f"{len(details)}"))
            if details
            else i18n.text("No deviation detected")
        )
        self.change_count = len(details)
        self.changes.setToolTip("\n".join(details))
        self.title.setText(i18n.text("Compare Stops"))
        if not (a.uid and b.uid):
            self.confirm.show()
            if not self.confirm.isChecked():
                self.note.setText(
                    i18n.text(
                        "Check both logs and confirm that they came from the same drone."
                    )
                )
                return
        self.note.setText(
            i18n.text(
                "Matching uses stick inputs and throttle before each stop. Each maneuver is used once."
            )
        )
        self.run.setEnabled(not self.worker and self.host.open_button.isEnabled())

    def start(self):
        if self.worker or not self.run.isEnabled():
            return
        self.reset()
        if not self.run.isEnabled():
            return
        self.run.setEnabled(False)
        self.title.setText(i18n.text("Searching for stops..."))
        self.worker = Worker(
            self.host.cache,
            self.selected(),
            self.axis.currentData(),
            self.confirm.isChecked(),
        )
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def finished(self):
        worker, self.worker = self.worker, None
        worker.deleteLater()
        if self.host.closing:
            self.host.task_finished()
            return
        self.reset()
        if worker.discarded:
            return
        if not worker.result:
            self.title.setText(i18n.text("Comparison unavailable"))
            self.note.setText(worker.error)
            return
        self.result = r = worker.result
        for tile, values in zip(self.tiles, r.metrics, strict=True):
            tile.display(*values)
        with QSignalBlocker(self.pair):
            self.pair.addItem(i18n.text("Median curves · all pairs"))
            for i, (left, right) in enumerate(r.pairs, 1):
                self.pair.addItem(
                    i18n.decimal(
                        i18n.text("Pair {0}    · A at {1} s · B at {2} s").format(
                            f"{i}", f"{left.relative_s:.3f}", f"{right.relative_s:.3f}"
                        )
                    )
                )
        self.pair.setVisible(bool(r.pairs))
        self.draw_pair(0)
        a, b = r.metrics[0]
        self.title.setText(
            i18n.text("The rebound has decreased")
            if b < a
            else i18n.text("The rebound has increased")
            if b > a
            else i18n.text("Rebound unchanged")
        )
        x, y = r.metrics[3]
        warnings = []
        if self.change_count > 1:
            warnings.append(i18n.text("Several settings differ between flights."))
        if x is not None and y > x:
            warnings.append(
                i18n.text(
                    "D-term noise increased. This index does not measure the motor temperature."
                )
            )
        if r.count < 5:
            warnings.append(
                i18n.text("Few comparable stops. Check the trend on another flight.")
            )
        self.warning.setText(" ".join(warnings))
        self.host.heading.refresh()

    def draw_pair(self, index):
        if not self.result or index < 0:
            return
        curves = (
            self.result.curves
            if index == 0
            else [s.curve for s in self.result.pairs[index - 1]]
        )
        self.plot.stops(
            [
                Series(GRID, (curve,), color)
                for curve, color in zip(curves, COLORS[1::-1], strict=True)
            ],
            ("A", "B"),
        )
        self.note.setText(
            (
                i18n.text(
                    "The curves show the median speed, oriented in the direction of the maneuver."
                )
                if not index
                else i18n.text(
                    "Only the curves show this pair. The indicators and the summary cover all pairs."
                )
            )
            + i18n.text(" The difference between flights does not establish a cause.")
        )

    def promote(self):
        if self.result:
            index = self.b.currentIndex()
            stored = self.store_reference(index, self.identity(index))
            with QSignalBlocker(self.a), QSignalBlocker(self.b):
                self.a.setCurrentIndex(self.b.currentIndex())
                self.b.setCurrentIndex(-1)
            self.changed()
            if not stored:
                self.show_reference(
                    i18n.text(
                        "Reference changed for this comparison only. Local registration impossible."
                    )
                )

    def prepare(self):
        if self.a.currentIndex() >= 0:
            session = self.flights[self.a.currentIndex()]
            other = (
                self.flights[self.b.currentIndex()]
                if self.b.currentIndex() >= 0
                else None
            )
            axis = self.axis.currentData()
            plan = comparison_plan(session, axis, self.result, other, self.change_count)
            show_plan(self.host, session, axis, plan, comparison=True)
