"""Guided overview. All links resolve against the active dashboard generation."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..analysis.health import AXIS, GROUPS, PRIORITIES, priority, summary
from .navigation import caption, icon
from .tracking_peaks import PeakDialog
from .welcome import drone_image, paragraph


def badge(label, text, tone):
    label.setText(text)
    if label.property("tone") != tone:
        label.setProperty("tone", tone)
        label.style().unpolish(label)
        label.style().polish(label)


def card(parent, title, stretch):
    frame = QFrame()
    frame.setObjectName("stepCard")
    parent.addWidget(frame, stretch)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(22, 18, 22, 18)
    layout.setSpacing(6)
    layout.addWidget(caption(title, "cardTitle"))
    return layout


class Entry(QPushButton):
    def __init__(self, title, symbol):
        super().__init__()
        self.setObjectName("healthEntry")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(64)
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 9, 4, 9)
        row.setSpacing(12)
        self.symbol = symbol
        self.image = caption("", "healthIcon")
        row.addWidget(self.image, 0, Qt.AlignmentFlag.AlignVCenter)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(caption(title, "entryTitle"))
        self.detail = caption("", "muted")
        self.detail.setWordWrap(True)
        self.detail.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        text.addWidget(self.detail)
        text.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        row.addLayout(text, 1)
        self.tag = caption("", "healthTag")
        row.addWidget(self.tag, 0, Qt.AlignmentFlag.AlignVCenter)
        self.title = title
        self.describe("", "›", "blue")

    def sizeHint(self):
        return self.layout().sizeHint()

    def minimumSizeHint(self):
        return self.layout().minimumSize()

    def describe(self, detail, state, tone):
        self.detail.setText(detail)
        badge(self.tag, state, tone)
        badge(self.image, "", tone)
        color = {
            "blue": "#8fbeff",
            "good": "#4cdeba",
            "warn": "#ffc174",
            "neutral": "#a1afc5",
        }[tone]
        self.image.setPixmap(icon(self.symbol, color).pixmap(20, 20))
        self.setAccessibleName(f"{self.title} · {detail} · {state}")


class HealthView(QScrollArea):
    def __init__(self, dashboard):
        super().__init__()
        self.panel = dashboard
        self.host = dashboard.host
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        body = QWidget()
        self.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(18)
        hero = QFrame()
        hero.setObjectName("healthHero")
        layout.addWidget(hero)
        row = QHBoxLayout(hero)
        row.setContentsMargins(28, 20, 16, 20)
        copy = QVBoxLayout()
        copy.setSpacing(9)
        row.addLayout(copy, 6)
        self.kicker = caption("", "step")
        self.title = caption("", "title")
        self.title.setWordWrap(True)
        self.description = paragraph("")
        for text in (self.kicker, self.title, self.description):
            copy.addWidget(text)
        self.action = QPushButton()
        self.action.setObjectName("primary")
        self.action.clicked.connect(self.follow)
        copy.addWidget(self.action, 0, Qt.AlignmentFlag.AlignLeft)
        row.addWidget(drone_image(), 4)
        self.columns = QHBoxLayout()
        self.columns.setSpacing(18)
        layout.addLayout(self.columns, 1)
        left = card(self.columns, i18n.text("Flight review"), 4)
        self.rows = []
        self.entries = []
        for i, ((title, _), symbol) in enumerate(
            zip(GROUPS, ("undo", "target", "wave", "bar", "tune"), strict=True)
        ):
            button = Entry(title, symbol)
            button.clicked.connect(
                lambda checked=False, index=i: self.inspect(self.rows[index].target)
            )
            left.addWidget(button, 1)
            self.entries.append(button)
        right = card(self.columns, i18n.text("Your journey"), 3)
        self.steps = []
        for i, (name, detail, symbol) in enumerate(
            (
                (
                    i18n.text("Check data"),
                    i18n.text("Quality and duration of the log"),
                    "file",
                ),
                (
                    i18n.text("Understanding the diagnosis"),
                    i18n.text("Examine detected phenomena"),
                    "pulse",
                ),
                (
                    i18n.text("Review settings"),
                    i18n.text("Find Betaflight Settings"),
                    "tune",
                ),
                (
                    i18n.text("Compare two flights"),
                    i18n.text("Measuring what has changed"),
                    "swap",
                ),
            )
        ):
            button = Entry(name, symbol)
            button.describe(detail, "›", "blue")
            button.clicked.connect(lambda checked=False, index=i: self.navigate(index))
            right.addWidget(button, 1)
            self.steps.append(button)
        self.tracking = QPushButton(i18n.text("Tracking by mode"))
        self.tracking.clicked.connect(self.inspect_tracking)
        right.addWidget(self.tracking)
        self.help = QPushButton(
            icon("book"),
            i18n.text("How do I read this report?"),
        )
        self.help.setObjectName("learn")
        self.help.clicked.connect(self.explain)
        right.addWidget(self.help, 0, Qt.AlignmentFlag.AlignLeft)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.columns.setDirection(
            QHBoxLayout.Direction.TopToBottom
            if event.size().width() < 865
            else QHBoxLayout.Direction.LeftToRight
        )

    def explain(self):
        QMessageBox.information(
            self,
            i18n.text("Read the summary"),
            i18n.text(
                "This summary covers free Acro segments outside CHIRP. The checks are experimental.\n\nTo be considered · Review this measurement.\nCheck prerequisites · Review the related check first.\nMeasured · the figure describes the flight, without verdict. The RMS gap summarizes the difference between command and movement.\nNo issues detected · the checks on this line did not indicate anything on the three axes.\nPartial or unassessed · Some evidence is missing or hidden.\n\nClick on a line to see the available measurements. No value is applied to the drone."
            ),
        )

    def inspect_tracking(self):
        session = self.host.explorer.session
        if not session or not session.get("tracking_sensitivity"):
            return
        dialog = PeakDialog(self, session)
        if dialog.exec():
            dialog.locate(self.host, session)
        dialog.deleteLater()

    def navigate(self, index):
        w = self.host
        if index == 0:
            s = w.explorer.session
            info = s.get("capabilities", {}).get("compatibility", {})
            status = "   ·   ".join(
                f"{label} {'✓' if info[key] else '—'}"
                for key, label in (
                    ("decoded", i18n.text("Decoded log")),
                    ("angular_units", "°/s"),
                    ("mode_identified", i18n.text("Mode")),
                    ("advisor_eligible", i18n.text("Tuning Advisor")),
                )
                if key in info
            )
            QMessageBox.information(
                self,
                i18n.text("Flight data"),
                (
                    i18n.text(
                        "{0} · Session {1}\n{2} · {3} · {4} frames\n{5}\n\n{6}\n\nThe quality of the log and the behaviour of the drone are assessed separately."
                    ).format(
                        f"{s['file']}",
                        f"{s['index']}",
                        f"{w.stats[0].text()}",
                        f"{w.stats[1].text()}",
                        f"{s['frames']}",
                        "\n".join(
                            filter(
                                None,
                                (
                                    w.coverage.text(),
                                    status,
                                    w.dashboard.angle_summary(),
                                ),
                            )
                        ),
                        f"{w.notes.text() or i18n.text('No decoding warning.')}",
                    )
                ),
            )
        elif index == 1 and "diagnostics" in self.panel.results:
            self.panel.open_diagnostics()
        else:
            w.tabs.setCurrentWidget(
                (w.summary, w.diagnostics, w.settings, w.before_after)[index]
            )

    def inspect(self, target):
        if isinstance(target, tuple):
            self.panel.open(*target)
        elif target:
            self.host.guided_check(target)
        else:
            self.navigate(0)

    def follow(self):
        if self.first:
            self.inspect(self.first)
        elif not self.panel.run.isEnabled():
            self.host.open_button.click()
        elif "advisor" not in self.panel.results:
            self.panel.run.click()
        else:
            self.navigate(1)

    def sync_actions(self):
        busy = self.host.diagnostics.worker is not None
        self.action.setEnabled(not busy and self.host.worker is None)
        for button, row in zip(self.entries, self.rows, strict=False):
            button.setEnabled(not busy or not isinstance(row.target, str))

    def refresh(self):
        d = self.panel
        data = d.results
        session = self.host.explorer.session
        self.tracking.setVisible(bool(session and session.get("tracking_sensitivity")))
        waiting = d.pending or bool(d.worker and d.generation == d.worker.generation)
        self.rows = summary(data, d.checks, waiting)
        for button, row in zip(self.entries, self.rows, strict=True):
            button.describe(row.detail, row.status, row.tone)
            button.setToolTip(
                i18n.text("View measurements")
                if row.target
                else i18n.text("See flight data")
            )
        self.first = priority(d.checks) if not waiting else None
        if self.first:
            rule, axis = self.first.split("/")
            title, detail = PRIORITIES[rule]
            count = sum(v in ("recommended", "confirm") for v in d.checks.values())
            label = i18n.text("{0} {1} to review · priority {2}").format(
                f"{count}",
                i18n.counted(count, "check", "checks"),
                f"{AXIS[axis]}",
            )
            action = i18n.text("Examine this check →")
        elif not d.run.isEnabled() and session.get("angle_tracking"):
            label, title, detail, action = (
                i18n.text("Measured"),
                "ANGLE",
                d.guidance(),
                i18n.text("Choose another flight"),
            )
        elif not d.run.isEnabled():
            label, title, detail, action = (
                i18n.text("Insufficient data"),
                i18n.text("Another flight is required"),
                d.guidance(),
                i18n.text("Choose another flight"),
            )
        elif waiting:
            label, title, detail, action = (
                i18n.text("Automatic analysis"),
                d.message,
                d.guidance(),
                i18n.text("Cancel Analysis"),
            )
        elif "advisor" not in data:
            label, title, detail, action = (
                i18n.text("Calculation interrupted"),
                i18n.text("Partial summary"),
                i18n.text(
                    "The available measurements remain visible. Rerun analysis to obtain the complete summary."
                ),
                i18n.text("Rerun analysis"),
            )
        elif "blocked" in d.checks.values():
            label, title, detail, action = (
                i18n.text("Prerequisite"),
                i18n.text("More checks needed"),
                i18n.text(
                    "A prior check prevents you from concluding. Review the measurements before changing the settings."
                ),
                i18n.text("View diagnostics →"),
            )
        elif data["advisor"][0].get("plan", {}).get("all_clear") and len(
            d.checks
        ) == len(data["advisor"][0]["cards"]):
            label, title, detail, action = (
                i18n.text("Analysis completed"),
                i18n.text("No issues found in the completed checks"),
                i18n.text(
                    "These observations relate only to the actions recorded on this flight."
                ),
                i18n.text("View diagnostics →"),
            )
        else:
            label, title, detail, action = (
                i18n.text("Analysis completed"),
                i18n.text("Partial summary", context="health"),
                i18n.text(
                    "The visible checks cover only part of the flight. Review the available measurements."
                ),
                i18n.text("View diagnostics →"),
            )
        self.kicker.setStyleSheet("color:#ffc174" if self.first else "")
        self.kicker.setText(label.upper())
        self.title.setText(title)
        self.description.setText(detail)
        self.action.setText(action)
        self.sync_actions()
        partial = session["status"] == "partial" or not d.run.isEnabled()
        self.steps[0].describe(
            i18n.text("Log with warnings") if partial else i18n.text("Decoded log"),
            "›",
            "warn" if partial else "good",
        )
