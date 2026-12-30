"""Small guided protocol for recording independent calibration pairs."""

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QSpinBox,
    QTabBar,
    QVBoxLayout,
)

from pid_tune import i18n

from ..advisor import personal
from ..advisor.multivol import recorded_step
from ..storage.profiles import live_flights
from .analysis_dialog import AnalysisDialog, Worker
from .before_after import ERRORS, number
from .gesture_check import GestureCheck
from .maneuvers import table
from .navigation import caption
from .repeatability import Balance
from .stop_response import fill
from .welcome import paragraph
from .witnesses import AXIS_NAMES

LABELS = (
    i18n.text("Repetition A/A"),
    i18n.text("Calibration A/B"),
    i18n.text("Validation A/B"),
)
GUIDE = (
    i18n.text(
        "Measure natural variability. Choose two flights with reference settings and comparable stops."
    ),
    i18n.text(
        "Choose a new A flight with constant settings and a B flight where only the parameter studied changes."
    ),
    i18n.text(
        "On two new files, compare A to the reference and B to the value already tested. Keep the same flight conditions."
    ),
)


class Personal(AnalysisDialog):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.cache = view.host.cache
        self.session = view.session
        self.axis = view.axis.currentData()
        row = view.rows[view.grid.currentRow()]
        self.setting = row.key
        self.worker = None
        self.setWindowTitle(i18n.text("Personal calibration"))
        self.resize(1050, 650)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        layout.addWidget(
            caption(
                i18n.text("SETTINGS / PERSONAL CALIBRATION"),
                "step",
            )
        )
        scope = (
            i18n.text("Three axes")
            if self.setting in personal.STAGES
            else AXIS_NAMES[self.axis]
        )
        self.scope = caption(f"{row.label} · {scope} · {row.current}", "cardTitle")
        layout.addWidget(self.scope)
        layout.addWidget(
            paragraph(
                i18n.text(
                    "Reference · {0} · Session {1}   — This file remains out of the test."
                ).format(f"{self.session['file']}", f"{self.session['index']}")
            )
        )
        self.mode = QTabBar()
        for title in LABELS:
            self.mode.addTab(title)
        layout.addWidget(self.mode)
        self.guide = paragraph("")
        self.guide.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:12px; color:#e4edfa"
        )
        layout.addWidget(self.guide)
        self.pickers = []
        line = QHBoxLayout()
        for title in (
            i18n.text("Flight A"),
            i18n.text("Second flight"),
        ):
            box = QComboBox()
            box.setAccessibleName(title)
            box.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            box.currentIndexChanged.connect(self.check)
            col = QVBoxLayout()
            col.addWidget(caption(title, "muted"))
            col.addWidget(box)
            line.addLayout(col, 1)
            self.pickers.append(box)
        self.minimum = QSpinBox()
        self.minimum.setRange(1, 1000)
        self.minimum.setValue(5)
        self.minimum.setAccessibleName(i18n.text("Minimum paired maneuvers per axis"))
        self.minimum.valueChanged.connect(self.check)
        col = QVBoxLayout()
        col.addWidget(caption(i18n.text("Min. matches / axis"), "muted"))
        col.addWidget(self.minimum)
        line.addLayout(col)
        layout.addLayout(line)
        self.message = paragraph("")
        layout.addWidget(self.message)
        self.progress = caption("", "entryTitle")
        self.progress.setWordWrap(True)
        layout.addWidget(self.progress)
        self.grid = table(
            [
                i18n.text("Pair · Value B"),
                i18n.text("Axis"),
                i18n.text("Maneuvers"),
                i18n.text("Rebound °/s"),
                i18n.text("Error °/s"),
                i18n.text("D power", context="personal"),
                i18n.text("Margin"),
            ]
        )
        self.grid.setShowGrid(False)
        self.grid.setAccessibleName(i18n.text("Differences in recorded pairs"))
        self.grid.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.grid.verticalHeader().setDefaultSectionSize(42)
        layout.addWidget(self.grid, 1)
        layout.addWidget(
            paragraph(
                i18n.text(
                    "Second flight deviations from the first. The maneuver threshold is set to the first record. Each file only serves once. These local measurements do not validate any PID or filter targets."
                )
            )
        )
        actions = QHBoxLayout()
        self.manage = QPushButton(i18n.text("My drones"))
        self.manage.clicked.connect(lambda: self.done(2))
        actions.addWidget(self.manage)
        self.balance = QPushButton(i18n.text("Calibration summary"))
        self.balance.clicked.connect(self.show_balance)
        actions.addWidget(self.balance)
        actions.addStretch()
        self.preview = QPushButton(i18n.text("Check maneuvers"))
        self.preview.setEnabled(False)
        self.preview.clicked.connect(self.show_preview)
        actions.addWidget(self.preview)
        self.run = QPushButton(i18n.text("Analyze and save the pair"))
        self.run.setObjectName("primary")
        self.run.setStyleSheet(
            "QPushButton:disabled {background:#202c40; color:#98a8bf; border:1px solid #344057}"
        )
        self.run.clicked.connect(self.start)
        actions.addWidget(self.run)
        self.close_button = QPushButton(i18n.text("Close"))
        self.close_button.clicked.connect(self.reject)
        actions.addWidget(self.close_button)
        layout.addLayout(actions)
        self.mode.currentChanged.connect(self.check)
        self.reload()

    def show_preview(self):
        self.check()
        if not self.preview.isEnabled():
            return
        dialog = GestureCheck(self)
        dialog.worker.start()
        try:
            dialog.exec()
        finally:
            dialog.worker.requestInterruption()
            dialog.worker.wait()
            dialog.deleteLater()

    def show_balance(self):
        dialog = Balance(self)
        if dialog.exec() and dialog.selection:
            role, keys = dialog.selection
            indices = {f.key: i for i, f in enumerate(self.flights)}
            self.mode.setCurrentIndex(personal.ROLES.index(role))
            for picker, key in zip(self.pickers, keys, strict=True):
                picker.setCurrentIndex(indices[key])
            self.check()
        dialog.deleteLater()

    def reload(self):
        self.preview.setEnabled(False)
        self.balance.setEnabled(False)
        self.book = None
        try:
            self.book = personal.read_book(
                self.cache, self.session, self.setting, self.axis
            )
            live = live_flights(self.cache, self.view.host.before_after.flights)
        except ERRORS as exc:
            self.run.setEnabled(False)
            self.mode.setEnabled(False)
            self.guide.setText(str(exc))
            self.message.setText(
                i18n.text(
                    "Open My drones to check associations, then return to Personal Calibration."
                )
            )
            return
        self.balance.setEnabled(True)
        self.imported = live
        book = self.book
        self.flights = [
            f for f in live if f.uid == book.reference.uid and f.key[0] not in book.used
        ]
        for i, box in enumerate(self.pickers):
            with QSignalBlocker(box):
                box.clear()
                box.setPlaceholderText(i18n.text("Import another flight"))
                for f in self.flights:
                    step = recorded_step(book.reference, f, book.key)
                    value = step.value if step.value is not None else "—"
                    box.addItem(f"{f.log['file']} · {f.log['index']}   /   {value}")
                box.setCurrentIndex(i if i < len(self.flights) else -1)
        if book.minimum:
            self.minimum.setValue(book.minimum)
        self.minimum.setEnabled(not book.minimum)
        self.mode.setEnabled(True)
        cal = book.values("calibration")
        pending = cal - book.values("validation")
        for i, role in enumerate(personal.ROLES):
            count = sum(e["role"] == role for e in book.entries)
            self.mode.setTabText(i, f"{i + 1}   {LABELS[i]} · {count}")
        self.mode.setCurrentIndex(
            0 if not book.values("repeat") else 2 if pending else 1
        )
        rows = []
        tips = []
        for e in book.entries:
            for axis, stats in e["results"].items():
                d = stats["deltas"]
                rows.append(
                    [
                        f"{LABELS[personal.ROLES.index(e['role'])]} · {e['value']}",
                        AXIS_NAMES[axis],
                        str(stats["count"]),
                        *(
                            number(d[k])
                            for k in (
                                "rebound",
                                "error_rms",
                                "d_power",
                                "margin_percent",
                            )
                        ),
                    ]
                )
                tips.append(
                    " → ".join(
                        f"{r['name']} · {r['index']} · {r['sha'][:8]}"
                        for r in e["files"]
                    )
                )
        fill(self.grid, rows)
        for i, tip in enumerate(tips):
            self.grid.item(i, 0).setToolTip(tip)
        if not book.values("repeat"):
            text = i18n.text("Next step · Measure a repeat A/A")
        elif pending:
            text = i18n.text("Values to be reproduced in validation · ") + ", ".join(
                map(str, sorted(pending))
            )
        elif not cal:
            text = i18n.text("Next step · Measuring an isolated change A/B")
        else:
            text = i18n.text(
                "Pairs collected · Open the calibration balance to compare the deviations"
            )
        if book.stale:
            text += i18n.text(
                " · {0} apart pair(s) after changing the profile or exclusions"
            ).format(f"{book.stale}")
        self.progress.setText(text)
        self.check()

    def check(self):
        self.preview.setEnabled(False)
        self.run.setEnabled(False)
        if not self.book or self.worker:
            return
        index = self.mode.currentIndex()
        self.role = personal.ROLES[index]
        guide = GUIDE[index]
        if self.role == "validation" and not self.book.values("validation"):
            guide += " " + i18n.text(
                "First validation locks the minimums in Calibration summary → Useful gain."
            )
        self.guide.setText(guide)
        if (
            recorded_step(
                self.book.reference, self.book.reference, self.book.key
            ).status
            != "repeat"
        ):
            self.message.setText(
                i18n.text(
                    "Incomplete reference configuration, inactive setting or non-modelizable filter. Check the log and profile."
                )
            )
            return
        selected = [p.currentIndex() for p in self.pickers]
        if min(selected) < 0:
            self.message.setText(
                i18n.text(
                    "With Ctrl+O, import the reference log and two other files from the same profile. Select the reference again in My Flights."
                )
            )
            return
        self.pair = [self.flights[i] for i in selected]
        try:
            self.book.check(*self.pair, self.role, self.minimum.value())
        except ValueError as exc:
            self.message.setText(str(exc))
            return
        self.message.setText(
            i18n.text(
                "Pair compatible with recorded settings. Check that equipment, propellers and battery are comparable."
            )
        )
        self.preview.setEnabled(True)
        self.run.setEnabled(True)

    def start(self):
        self.check()
        if not self.run.isEnabled():
            return
        for widget in (
            *self.pickers,
            self.minimum,
            self.mode,
            self.run,
            self.preview,
            self.manage,
            self.balance,
        ):
            widget.setEnabled(False)
        self.message.setText(
            i18n.text("Matching stops and controlling motor margins...")
        )
        self.close_button.setText(i18n.text("Cancel"))
        self.worker = Worker(
            self,
            personal.measure,
            self.cache,
            self.book,
            [f.log for f in self.pair],
            self.role,
            self.minimum.value(),
        )
        self.worker.finished.connect(self.finish)
        self.worker.start()

    def finish(self):
        job = self.worker
        self.worker = None
        job.deleteLater()
        if not self.close_button.isEnabled():
            self.reject()
            return
        self.close_button.setText(i18n.text("Close"))
        for widget in (*self.pickers, self.mode, self.manage, self.balance):
            widget.setEnabled(True)
        self.minimum.setEnabled(not self.book.minimum)
        self.check()
        if not job.result:
            self.message.setText(job.error or i18n.text("Analysis interrupted."))
            return
        try:
            personal.save(self.cache, self.book, job.result)
        except ERRORS as exc:
            self.message.setText(str(exc))
            return
        self.reload()


def show_calibration(view):
    dialog = Personal(view)
    try:
        if dialog.exec() == 2:
            view.host.open_profiles()
    finally:
        if dialog.worker:
            dialog.worker.requestInterruption()
            dialog.worker.wait()
        dialog.deleteLater()
