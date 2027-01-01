"""Local drone library and explicit, session-specific hardware decisions."""

import sqlite3

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from pid_tune import i18n

from ..storage import profiles as store
from .configuration import ConfigurationDialog
from .maneuvers import table
from .response import label
from .stop_response import fill

FIELDS = {
    "name": i18n.text("Name *"),
    "size_in": i18n.text("Size (inches)"),
    "mass_g": i18n.text("Mass with battery (g)"),
    "motors": i18n.text("Motors"),
    "kv_rpm_per_v": i18n.text("KV (rpm/V)"),
    "poles": i18n.text("Motor poles"),
    "props": i18n.text("Propellers"),
    "board": i18n.text("Flight controller"),
    "esc": "ESC",
    "battery": i18n.text("Reference battery"),
}


def photo_bytes(path):
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > 50_000_000:
        raise ValueError(i18n.text("Photo illegible or greater than 50 megapixels."))
    if max(size.width(), size.height()) > 512:
        reader.setScaledSize(size.scaled(512, 512, Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read().convertToFormat(QImage.Format.Format_RGB32)
    if image.isNull():
        raise ValueError(i18n.text("Unreadable photo."))
    clean = QImage(
        image.constBits(),
        image.width(),
        image.height(),
        image.bytesPerLine(),
        image.format(),
    )
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    if not clean.save(buf, "PNG"):
        raise ValueError(i18n.text("Could not convert photo."))
    return bytes(buf.data())


def number(field, text):
    if field not in ("poles", "mass_g", "kv_rpm_per_v", "size_in"):
        return text
    if not text:
        return None
    try:
        return int(text) if field == "poles" else float(text.replace(",", "."))
    except ValueError as exc:
        raise ValueError(
            i18n.text("Invalid value for {0}.").format(f"{FIELDS[field]}")
        ) from exc


def button(layout, title, action):
    b = QPushButton(title)
    b.clicked.connect(action)
    layout.addWidget(b)
    return b


class Editor(QDialog):
    def __init__(self, parent, profile, flight):
        super().__init__(parent)
        self.setWindowTitle(
            i18n.text("Change the drone") if profile else i18n.text("New drone")
        )
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.fields = {}
        for key, title in FIELDS.items():
            value = getattr(profile.hardware, key) if profile else None
            if not profile and flight:
                value = {
                    "name": flight.log["craft"],
                    "board": flight.log["board"],
                    "poles": flight.recorded,
                }.get(key)
            field = QLineEdit(str(value or ""))
            field.setPlaceholderText(
                i18n.text("Mandatory") if key == "name" else i18n.text("Unknown")
            )
            field.setMaxLength(200)
            form.addRow(title, field)
            self.fields[key] = field
        row = QHBoxLayout()
        layout.addLayout(row)
        self.preview = QLabel()
        row.addWidget(self.preview)
        button(row, i18n.text("Photo..."), self.choose)
        button(row, i18n.text("Remove"), lambda: self.display(None))
        self.display(profile.photo if profile else None)
        self.error = label()
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            i18n.text("Local photo"),
            "",
            "Images (*.jpg *.jpeg *.png *.JPG *.JPEG *.PNG)",
        )
        if path:
            try:
                self.display(photo_bytes(path))
                self.error.clear()
            except ValueError as exc:
                self.error.setText(str(exc))

    def display(self, photo):
        self.photo = photo
        pix = QPixmap()
        if photo and pix.loadFromData(photo):
            self.preview.setPixmap(
                pix.scaled(80, 60, Qt.AspectRatioMode.KeepAspectRatio)
            )
        else:
            self.preview.setText(i18n.text("No photo"))

    def accept(self):
        try:
            self.hardware = store.Hardware(
                **{k: number(k, v.text().strip()) for k, v in self.fields.items()}
            )
        except ValueError as exc:
            self.error.setText(str(exc))
            return
        super().accept()


def describe(h):
    return " · ".join(
        f"{title.rstrip(' *')} {getattr(h, k)}"
        for k, title in FIELDS.items()
        if getattr(h, k)
    )


class ProfilesDialog(QDialog):
    def __init__(self, parent, cache, session):
        super().__init__(parent)
        self.cache = cache
        self.setWindowTitle(i18n.text("Drones · local library"))
        self.resize(1060, 730)
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.profiles = QComboBox()
        self.profiles.currentIndexChanged.connect(self.profile_changed)
        top.addWidget(self.profiles, 1)
        button(top, i18n.text("New..."), lambda: self.edit(False))
        self.modify = button(top, i18n.text("Edit..."), lambda: self.edit(True))
        self.archive = button(top, i18n.text("Archive"), self.toggle)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.photo = QLabel()
        row.addWidget(self.photo)
        self.hardware = label()
        row.addWidget(self.hardware, 1)
        filters = QHBoxLayout()
        layout.addLayout(filters)
        self.only = QCheckBox(i18n.text("Flights from this drone"))
        self.only.toggled.connect(self.filter)
        filters.addWidget(self.only)
        self.filters = []
        for title in (
            "Firmware",
            i18n.text("Date (YYYY-MM-DD)"),
            i18n.text("Adjusting or material"),
        ):
            box = QLineEdit()
            box.setPlaceholderText(title)
            box.textChanged.connect(self.filter)
            filters.addWidget(box)
            self.filters.append(box)
        self.grid = table(
            [
                i18n.text("Source · session"),
                i18n.text("Date of flight"),
                i18n.text("Log name"),
                i18n.text("Board"),
                "Firmware",
                i18n.text("Drone confirmed"),
            ]
        )
        self.grid.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Interactive
        )
        self.grid.setColumnWidth(0, 245)
        self.grid.currentCellChanged.connect(self.selected)
        layout.addWidget(self.grid, 2)
        self.info = label()
        layout.addWidget(self.info)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.link = button(
            row,
            i18n.text("Confirm the association"),
            lambda: self.assign(True),
        )
        self.unlink = button(row, i18n.text("Unlink"), lambda: self.assign(False))
        self.compare = button(
            row,
            i18n.text("Compare settings..."),
            self.compare_settings,
        )
        row.addStretch()
        self.poles = QLineEdit()
        self.poles.setMaximumWidth(135)
        self.poles.setPlaceholderText(i18n.text("Automatic"))
        row.addWidget(QLabel(i18n.text("Session poles")))
        row.addWidget(self.poles)
        self.apply = button(row, i18n.text("Save"), self.correct)
        self.settings = table(
            [
                i18n.text("Observed setting"),
                i18n.text("Raw value"),
                i18n.text("Unit"),
                i18n.text("Source in the header"),
            ]
        )
        layout.addWidget(self.settings, 1)
        self.message = label()
        layout.addWidget(self.message)
        self.rows = []
        self.flight = None
        self.reload(key=(session.get("sha256"), session.get("offset")))

    def reload(self, uid=None, key=None):
        self.items, self.flights = store.library(self.cache)
        self.names = {
            p.uid: p.hardware.name
            + " · "
            + p.uid[:8]
            + (i18n.text(" (archived)") if p.archived else "")
            for p in self.items
        }
        active = next((f for f in self.flights if f.key == key), None)
        if active and not uid:
            uid = active.uid
        self.profiles.blockSignals(True)
        self.profiles.clear()
        self.profiles.addItem(i18n.text("Choosing a drone..."), None)
        for p in self.items:
            self.profiles.addItem(self.names[p.uid], p.uid)
        self.profiles.setCurrentIndex(max(0, self.profiles.findData(uid)))
        self.profiles.blockSignals(False)
        self.profile_changed()
        if active in self.rows:
            self.grid.selectRow(self.rows.index(active))

    def profile_changed(self):
        uid = self.profiles.currentData()
        self.profile = p = next((p for p in self.items if p.uid == uid), None)
        self.archive.setEnabled(bool(p))
        self.modify.setEnabled(bool(p))
        self.archive.setText(
            i18n.text("Restore") if p and p.archived else i18n.text("Archive")
        )
        self.hardware.setText(
            describe(p.hardware)
            if p
            else i18n.text(
                "Choose or create a drone, then select a flight to confirm its association."
            )
        )
        self.photo.clear()
        pix = QPixmap()
        if p and p.photo and pix.loadFromData(p.photo):
            self.photo.setPixmap(
                pix.scaled(110, 75, Qt.AspectRatioMode.KeepAspectRatio)
            )
        self.filter()

    def filter(self):
        previous = self.flight
        self.grid.setRowCount(0)
        self.selected(-1)
        lines = []
        self.rows = []
        for f in self.flights:
            s = f.log
            if self.only.isChecked() and f.uid != self.profiles.currentData():
                continue
            values = (
                s["firmware"],
                s["start_datetime"],
                " ".join(f"{k}={v.get('raw')}" for k, v in s["parameters"].items())
                + " "
                + (describe(f.snapshot) if f.snapshot else ""),
            )
            if any(
                box.text().strip().casefold() not in (v or "").casefold()
                for box, v in zip(self.filters, values, strict=True)
            ):
                continue
            lines.append(
                [
                    f"{s['file'] or f.key[0][:10]} · {s['index'] or '@' + str(f.key[1])}",
                    (s["start_datetime"] or i18n.text("Unknown", context="profiles"))[
                        :10
                    ],
                    s["craft"] or "—",
                    s["board"] or "—",
                    (s["firmware"] or "—").removeprefix("Betaflight "),
                    self.names.get(f.uid, i18n.text("Unassigned")),
                ]
            )
            self.rows.append(f)
        fill(self.grid, lines)
        for i, flight in enumerate(self.rows):
            self.grid.item(i, 0).setToolTip(
                f"{lines[i][0]} · {flight.key[0]} · offset {flight.key[1]}"
            )
            self.grid.item(i, 1).setToolTip(
                flight.log["start_datetime"] or i18n.text("Unknown", context="profiles")
            )
            self.grid.item(i, 4).setToolTip(flight.log["firmware"] or "—")
        if lines:
            self.grid.selectRow(
                self.rows.index(previous) if previous in self.rows else 0
            )

    def selected(self, row, *_):
        self.message.clear()
        self.flight = f = self.rows[row] if row >= 0 else None
        self.link.setEnabled(bool(f and self.profile and not self.profile.archived))
        self.compare.setEnabled(bool(f and len(self.flights) > 1))
        self.unlink.setEnabled(bool(f and f.uid))
        self.apply.setEnabled(bool(f))
        self.poles.setEnabled(bool(f))
        self.poles.setText(str(f.correction or "") if f else "")
        self.info.clear()
        self.settings.setRowCount(0)
        if not f:
            return
        suggestions = [self.names[p.uid] for p in self.items if f.suggests(p)]
        parts = [
            i18n.text("Confirmed equipment · ") + describe(f.snapshot)
            if f.snapshot
            else i18n.text("No drone confirmed")
        ]
        if (
            f.snapshot
            and f.snapshot.board
            and f.log["board"]
            and f.snapshot.board.casefold() != f.log["board"].strip().casefold()
        ):
            parts.append(i18n.text("Map different from that of the log."))
        if suggestions and not f.uid:
            parts.append(
                i18n.text("Compatible name and board · ") + ", ".join(suggestions)
            )
        poles, origin = f.poles
        profile = f.snapshot.poles if f.snapshot else None
        conflict = len({v for v in (profile, f.recorded, f.correction) if v}) > 1
        parts.append(
            (
                i18n.text("Logged poles {0} · RPM analyses {1} ({2})").format(
                    f"{f.recorded or '—'}", f"{poles or '—'}", f"{origin}"
                )
            )
            + (i18n.text(" · conflicting values") if conflict else "")
        )
        self.info.setText("\n".join(parts))
        fill(
            self.settings,
            [
                [
                    k,
                    str(v.get("raw") if v.get("raw") is not None else "—"),
                    v.get("unit") or "—",
                    v.get("native_source") or v.get("source") or "—",
                ]
                for k, v in f.log["parameters"].items()
                if not v.get("derived_from")
            ],
        )

    def compare_settings(self):
        dialog = ConfigurationDialog(self, self.flights, self.flight)
        dialog.exec()
        dialog.deleteLater()

    def change(self, action):
        key = self.flight.key if self.flight else None
        try:
            result = action()
            self.reload(result.uid if result else self.profiles.currentData(), key)
            self.message.setText(i18n.text("Recorded in the local library."))
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.message.setText(str(exc))

    def edit(self, existing):
        p = self.profile if existing else None
        d = Editor(self, p, self.flight)
        if d.exec():
            self.change(
                lambda: store.save(
                    self.cache,
                    d.hardware,
                    d.photo,
                    previous=p,
                    archived=p.archived if p else False,
                )
            )
        d.deleteLater()

    def toggle(self):
        p = self.profile
        self.change(
            lambda: store.save(
                self.cache, p.hardware, p.photo, previous=p, archived=not p.archived
            )
        )

    def assign(self, link):
        f = self.flight
        p = self.profile if link else None
        if (
            f.uid
            and link
            and QMessageBox.question(
                self,
                i18n.text("Replace confirmed equipment"),
                (
                    i18n.text(
                        "Replace the copy of the material for this session with that for {0} ?"
                    ).format(f"{self.names[p.uid]}")
                ),
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.change(lambda: store.associate(self.cache, f, p))

    def correct(self):
        self.change(
            lambda: store.correct(
                self.cache, self.flight, number("poles", self.poles.text().strip())
            )
        )
