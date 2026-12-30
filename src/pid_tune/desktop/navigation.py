"""Guided navigation over the same session and panels as the expert workspace."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

PATHS = {
    "help": "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M9 9a3 3 0 1 1 4 2.8Q12 12 12 14 M12 17v.1",
    "undo": "M3 11a9 9 0 1 1 2 7M3 5v6h6",
    "bar": "M4 20v-4m5 4v-9m5 9V7m5 13V3",
    "target": "M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M12 1v6m0 10v6M1 12h6m10 0h6M12 12h.1",
    "home": "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    "pulse": "M2 12h5l3-9 4 18 3-9h5",
    "tune": "M3 6h4m4 0h10M3 12h11m4 0h3M3 18h5m4 0h9 M7 4h4v4H7z M14 10h4v4h-4z M8 16h4v4H8z",
    "swap": "M3 7h17l-4-4M21 17H4l4 4",
    "plus": "M12 4v16M4 12h16",
    "file": "M3 5h7l2 3h9v12H3z",
    "book": "M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
    "drone": "M5 5l14 14M19 5 5 19M9 5a4 4 0 1 1-8 0 4 4 0 1 1 8 0M23 5a4 4 0 1 1-8 0 4 4 0 1 1 8 0M9 19a4 4 0 1 1-8 0 4 4 0 1 1 8 0M23 19a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
    "wave": "M2 12h2m2-4v8m3-12v16m3-14v12m3-9v6m3-9v12m3-6h1",
}


def icon(key, color="#b1c8e8", size=20):
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
    <path d="{PATHS[key]}" stroke="{color}" fill="none" stroke-width="1.7"
    stroke-linejoin="round" stroke-linecap="round"/></svg>'''
    image = QPixmap(size * 2, size * 2)
    image.fill(Qt.GlobalColor.transparent)
    with QPainter(image) as painter:
        QSvgRenderer(svg.encode()).render(painter)
    image.setDevicePixelRatio(2)
    return QIcon(image)


def caption(text, role):
    label = QLabel(text)
    label.setObjectName(role)
    return label


def flight_actions(host, menu):
    """Keep the original import order, including sessions with decoding errors."""
    sessions = host.sessions
    for i, session in enumerate(host.entries):
        parts = [session.get("craft"), sessions.item(i).text().replace("\n", " · ")]
        if (duration := session.get("duration_s")) is not None:
            minutes, seconds = divmod(round(duration), 60)
            parts.append(f"{minutes} min {seconds:02d} s")
        text = " · ".join(filter(None, parts))
        action = menu.addAction(text.replace("&", "&&"))
        action.setCheckable(True)
        action.setChecked(i == sessions.currentRow())
        action.triggered.connect(
            lambda checked=False, row=i: sessions.setCurrentRow(row)
        )


class Sidebar(QFrame):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setObjectName("sidebar")
        self.compact = None
        self.buttons = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 18)
        layout.setSpacing(4)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = caption("", "logo")
        logo.setPixmap(icon("pulse", "#ffffff", 26).pixmap(26, 26))
        brand.addWidget(logo, 0, Qt.AlignmentFlag.AlignLeft)
        brand.addWidget(
            caption('PID <span style="color:#77afff">Tune</span>', "brand"), 1
        )
        layout.addLayout(brand)
        layout.addSpacing(20)

        def add(key, text, slot=None):
            button = QPushButton(icon(key), text)
            button.setIconSize(QSize(20, 20))
            if slot:
                button.clicked.connect(slot)
            button.setAccessibleName(text)
            button.setToolTip(text)
            self.buttons.append(button)
            layout.addWidget(button)
            return button

        self.importer = add(
            "plus",
            i18n.text("Import a flight"),
            host.open_button.click,
        )
        self.importer.setObjectName("importFlight")
        self.importer.setToolTip(i18n.text("Open BBL or BFL files (Ctrl+O)"))
        layout.addWidget(caption(i18n.text("MY WORKFLOW"), "category"))
        self.links = {}
        for page, key, text in (
            (host.summary, "home", i18n.text("Overview")),
            (host.diagnostics, "pulse", i18n.text("Diagnostics")),
            (host.settings, "tune", i18n.text("Settings")),
            (host.before_after, "swap", i18n.text("Before / After")),
        ):
            button = add(
                key, text, lambda checked=False, p=page: host.tabs.setCurrentWidget(p)
            )
            button.setCheckable(True)
            button.setAutoExclusive(True)
            self.links[page] = button
        layout.addWidget(caption(i18n.text("LIBRARY"), "category"))
        self.drones = add("drone", i18n.text("My drones"), host.drones.click)
        self.flights = add("file", i18n.text("My flights"))
        menu = QMenu(self.flights)
        self.flights.setMenu(menu)
        menu.aboutToShow.connect(self.flight_menu)
        layout.addStretch()
        self.guide = add("book", i18n.text("Pilot’s Guide"), host.open_guide)
        self.expert = add(
            "wave",
            i18n.text("Expert mode"),
            lambda: host.set_guided(False),
        )

        self.adapt(host.width())

    def adapt(self, width):
        compact = width < 1050
        if compact == self.compact:
            return
        self.compact = compact
        self.setFixedWidth(80 if compact else 232)
        for label in self.findChildren(QLabel):
            if label.objectName() in ("brand", "category"):
                label.setVisible(not compact)
        for button in self.buttons:
            button.setText("" if compact else button.accessibleName())

    def flight_menu(self):
        menu = self.flights.menu()
        menu.clear()
        flight_actions(self.host, menu)

    def refresh(self):
        w = self.host
        self.drones.setEnabled(w.drones.isEnabled())
        self.importer.setEnabled(w.open_button.isEnabled())
        self.flights.setEnabled(bool(w.entries) and w.open_button.isEnabled())
        for page, button in self.links.items():
            button.setEnabled(bool(w.explorer.session))
            if page is w.tabs.currentWidget():
                button.setChecked(True)


class GuidedHeading(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 10)
        text = QVBoxLayout()
        layout.addLayout(text, 1)
        self.heading = caption("", "pageTitle")
        self.hint = caption("", "muted")
        self.hint.setWordWrap(True)
        text.addWidget(self.heading)
        text.addWidget(self.hint)
        self.next = QPushButton()
        self.next.setObjectName("primary")
        self.next.clicked.connect(self.advance)
        layout.addWidget(self.next)
        self.quality = QPushButton(icon("bar"), i18n.text("Flight data"))
        self.quality.setObjectName("learn")
        self.quality.clicked.connect(lambda: host.dashboard.health.navigate(0))
        layout.addWidget(self.quality)
        self.refresh_button = QPushButton(i18n.text("Refresh"))
        self.refresh_button.clicked.connect(lambda: host.dashboard.run.click())
        layout.addWidget(self.refresh_button)

    def advance(self):
        w = self.host
        page = w.tabs.currentWidget()
        if page is w.before_after:
            w.before_after.promote()
        elif page is w.settings:
            w.guided_settings.prepare()
        elif page is w.summary:
            w.tabs.setCurrentWidget(w.diagnostics)
        elif page is w.diagnostics:
            w.guided_advisor.settings()

    def refresh(self):
        w = self.host
        page = w.tabs.currentWidget()
        if page not in w.sidebar.links:
            return
        hint, action = {
            w.summary: (
                w.dashboard.guidance(),
                i18n.text("View diagnostics →"),
            ),
            w.diagnostics: (
                i18n.text("Tuning Advisor · Free-flight checks in priority order."),
                i18n.text("See relevant settings →"),
            ),
            w.settings: (
                i18n.text(
                    "Values recorded in the Betaflight log of the selected flight."
                ),
                i18n.text("Prepare the next flight →"),
            ),
            w.before_after: (
                w.before_after.hint(),
                i18n.text("Take B as reference ✓") if w.before_after.result else "",
            ),
        }[page]
        self.heading.setText(w.sidebar.links[page].accessibleName())
        self.hint.setText(hint)
        overview = page is w.summary
        self.next.setVisible(bool(action) and not overview)
        self.quality.setVisible(overview)
        self.refresh_button.setVisible(
            overview and "advisor" in w.dashboard.results and not w.dashboard.worker
        )
        if overview and (s := w.explorer.session):
            if s.get("duration_s") is not None:
                minutes, seconds = divmod(round(s["duration_s"]), 60)
                self.hint.setText(
                    f"{i18n.text('Session')} {s['index']} · {minutes} min {seconds:02d} s   ·   {hint}"
                )
            self.quality.setText(
                i18n.text("Limited data")
                if not w.dashboard.run.isEnabled()
                else i18n.text("Data with warnings")
                if s["status"] == "partial"
                else i18n.text("Usable data")
            )
        self.next.setText(action)
        self.next.setEnabled(w.open_button.isEnabled())
