"""Flight selector and offline, page-specific guidance for the four guided views."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from .navigation import caption, flight_actions, icon


class FlightHeader(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(12)
        self.picker = QPushButton(icon("drone", "#77afff", 24), "")
        self.picker.setIconSize(QSize(24, 24))
        self.picker.setObjectName("dronePicker")
        self.picker.setAccessibleName(i18n.text("Choose a drone or flight"))
        self.picker.setMenu(QMenu(self.picker))
        self.picker.menu().aboutToShow.connect(self.populate)
        line.addWidget(self.picker)
        self.firmware = caption("", "muted")
        self.firmware.setTextFormat(Qt.TextFormat.PlainText)
        line.addWidget(self.firmware)
        self.file = caption("", "muted")
        self.file.setTextFormat(Qt.TextFormat.PlainText)
        self.file.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        line.addWidget(self.file, 1)
        self.label = ""
        self.filename = ""

    def populate(self):
        menu = self.picker.menu()
        menu.clear()
        if self.host.entries:
            menu.addSection(i18n.text("Active flight · choose a session"))
            flight_actions(self.host, menu)
            menu.addSeparator()
        menu.addAction(
            icon("drone"),
            i18n.text("Manage my drones..."),
            self.host.drones.click,
        )
        menu.addAction(
            icon("plus"),
            i18n.text("Import a flight…"),
            self.host.open_button.click,
        )

    def refresh(self):
        w = self.host
        s = w.explorer.session
        profile = w.dashboard.hardware if s else None
        self.label = (
            profile.name
            if profile
            else s.get("craft") or (i18n.text("Unknown drone") if s else "PID Tune")
        )
        if profile and profile.size_in:
            self.label += i18n.decimal(f" {profile.size_in:g}″")
        self.picker.setEnabled(w.open_button.isEnabled())
        fw = s.get("firmware") or ""
        self.firmware.setText(" ".join(fw.split()[:2])[:32])
        self.firmware.setToolTip(fw)
        self.firmware.setVisible(bool(fw))
        self.filename = (
            f"{s['file']} · {i18n.text('Session')} {s['index']}"
            if s
            else w.sessions.currentItem().text().splitlines()[0]
            if w.sessions.currentItem()
            else "Blackbox"
        )
        identity = (
            i18n.text("Profile confirmed", context="guided_header")
            if profile
            else i18n.text("Log Name · Profile not confirmed")
            if s
            else ""
        )
        self.picker.setToolTip(
            "\n".join(filter(None, [self.label, identity, self.filename, fw]))
        )
        self.file.setToolTip(self.filename)
        self.fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def fit(self):
        width = max(65, min(255, self.width() // 3))
        text = self.picker.fontMetrics().elidedText(
            self.label, Qt.TextElideMode.ElideRight, width
        )
        self.picker.setText(text.replace("&", "&&"))
        available = self.width() - self.picker.sizeHint().width() - 24
        if not self.firmware.isHidden():
            available -= self.firmware.sizeHint().width()
        metrics = self.file.fontMetrics()
        text = self.filename
        if metrics.horizontalAdvance(text) > available and self.host.explorer.session:
            session = self.host.explorer.session
            text = f"{session['file']} · S{session['index']}"
        self.file.setText(
            metrics.elidedText(text, Qt.TextElideMode.ElideMiddle, max(0, available))
        )


class GuidedHelp(QDialog):
    def __init__(self, w):
        super().__init__(w)
        self.setWindowTitle(i18n.text("Pilot’s Guide · Guided Mode"))
        self.setFixedWidth(490)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)
        layout.addWidget(caption(i18n.text("GUIDED WORKFLOW"), "step"))
        page = w.tabs.currentWidget()
        active = bool(w.explorer.session)
        if active and page in w.sidebar.links:
            title = w.sidebar.links[page].accessibleName()
            intro, action, slot = {
                w.summary: (
                    i18n.text(
                        "First, read the summary and the quality of the log. Review flagged items before changing any settings."
                    ),
                    i18n.text("View diagnostics"),
                    lambda: w.tabs.setCurrentWidget(w.diagnostics),
                ),
                w.diagnostics: (
                    i18n.text(
                        "Choose a check and an axis. Compare flagged events with similar maneuvers. Select See the evidence for detailed measurements."
                    ),
                    i18n.text("See relevant settings"),
                    w.guided_advisor.settings,
                ),
                w.settings: (
                    i18n.text(
                        "Select a row to learn what the setting does. Current shows the logged value. A dash under Target means no suggestion is available. Review priority checks before making changes."
                    ),
                    i18n.text("Compare on this axis"),
                    w.before_after.from_settings,
                ),
                w.before_after: (
                    i18n.text(
                        "Import the two flights together. Choose A as a reference and B as a test, then check the drone and the axis. Variations on comparable maneuvers do not demonstrate the cause of the change."
                    ),
                    i18n.text("Plan a follow-up flight"),
                    w.before_after.prepare,
                ),
            }[page]
        else:
            title = i18n.text("Open a Blackbox log")
            intro = i18n.text(
                "Place a BBL or BFL file in the window. If a file cannot be read, choose another session in My Flights or import another log."
            )
            action, slot = (
                i18n.text("Import a flight"),
                w.open_button.click,
            )
        self.title = caption(title, "cardTitle")
        layout.addWidget(self.title)
        for text in (
            intro,
            i18n.text(
                "Select a flight in the upper left. Expert mode gives access to curves, spectra and events."
            ),
        ):
            label = caption(text, "welcomeText")
            label.setWordWrap(True)
            layout.addWidget(label)
            label.ensurePolished()
            margins = layout.contentsMargins()
            label.setMinimumHeight(
                label.heightForWidth(self.width() - margins.left() - margins.right())
            )
        self.action = QPushButton(action + " →")
        self.action.setObjectName("primary")
        self.action.setEnabled(w.open_button.isEnabled())
        self.action.clicked.connect(self.accept)
        self.action.clicked.connect(slot)
        layout.addWidget(self.action)
        examples = QPushButton(i18n.text("Complete guide and examples · F2"))
        examples.clicked.connect(self.accept)
        examples.clicked.connect(w.open_guide)
        layout.addWidget(examples)
