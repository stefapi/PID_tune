"""Portable channel layouts, independent of flight identity and time selection."""

import json
import re
from dataclasses import asdict, dataclass

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from pid_tune import i18n

from ..analysis.explorer import catalogue

COLORS = (
    "#b397ff",
    "#5de0cb",
    "#f9b764",
    "#72baff",
    "#ff8395",
    "#dadd86",
    "#dec5a1",
    "#ff98e6",
)


@dataclass(frozen=True)
class Track:
    name: str
    color: str
    hidden: bool = False
    separate: bool = False
    low: float | None = None
    high: float | None = None

    def __post_init__(self):
        if (
            not isinstance(self.name, str)
            or not self.name
            or not re.fullmatch("#[0-9a-fA-F]{6}", self.color)
        ):
            raise ValueError("Invalid channel")
        if not isinstance(self.hidden, bool) or not isinstance(self.separate, bool):
            raise TypeError("Invalid flags")
        if (self.low is not None or self.high is not None) and (
            self.low is None
            or self.high is None
            or not (-1e12 <= self.low < self.high <= 1e12)
        ):
            raise ValueError("Invalid scale")


def tracks(names: list[str]) -> list[Track]:
    return [Track(name, COLORS[i % len(COLORS)]) for i, name in enumerate(names)]


def load_views(settings: QSettings) -> dict[str, list[Track]]:
    # Empty key denotes the working copy. Migrate the original channel list.
    saved = settings.value("channels", ["gyroADC[0]"], type=list)
    names = (
        [k for k in saved if isinstance(k, str) and k][:8]
        if isinstance(saved, list)
        else []
    )
    views = {"": tracks(names or ["gyroADC[0]"])}
    try:
        raw = json.loads(str(settings.value("views/v1", "{}")))
    except TypeError, ValueError:
        return views
    if isinstance(raw, dict):
        for name, rows in raw.items():
            try:
                if isinstance(rows, list) and 1 <= len(rows) <= 8:
                    items = [Track(**row) for row in rows]
                    if len({t.name for t in items}) == len(items) and any(
                        not t.hidden for t in items
                    ):
                        views[name] = items
            except TypeError, ValueError:
                continue
    return views


def write_settings(settings: QSettings, values: dict[str, str]) -> bool:
    # QSettings retains the first error on an instance. A new handle lets a
    # later attempt succeed once the directory becomes writable again.
    writer = QSettings(settings.fileName(), QSettings.Format.IniFormat)
    previous = {key: writer.value(key) for key in values}
    if writer.status() != QSettings.Status.NoError:
        return False
    for key, value in values.items():
        writer.setValue(key, value)
    writer.sync()
    if writer.status() == QSettings.Status.NoError:
        return True
    # Roll back Qt's shared in-memory cache too. A subsequent sync must not
    # publish a model change the user was told had failed.
    for key, old in previous.items():
        if old is None:
            writer.remove(key)
        else:
            writer.setValue(key, old)
    return False


def save_views(settings: QSettings, views: dict[str, list[Track]]) -> bool:
    payload = json.dumps({k: [asdict(t) for t in v] for k, v in views.items()})
    return write_settings(settings, {"views/v1": payload})


class ChannelDialog(QDialog):
    def __init__(self, parent, session: dict, selected: list[Track]):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Custom View Channels"))
        self.resize(620, 560)
        layout = QVBoxLayout(self)
        search = QLineEdit()
        search.setPlaceholderText(i18n.text("Find a signal or unit"))
        layout.addWidget(search)
        self.items = QListWidget()
        self.items.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        layout.addWidget(self.items)
        signals = catalogue(session)
        self.invalid: dict[str, tuple[float, float]] = {}
        self.styles = {t.name: t for t in selected}
        self.result_tracks: list[Track] = []
        for i, name in enumerate(dict.fromkeys([*self.styles, *signals])):
            if name == "time":
                continue
            c = signals.get(name)
            info = "absent"
            if c:
                source = (
                    i18n.text("calculated")
                    if c.operation != "native"
                    else i18n.text("normalized")
                    if session["fields"][name].get("raw_scale", "1") != "1"
                    else i18n.text("logged")
                )
                info = f"{c.unit}   ·   {source}"
            item = QListWidgetItem(f"{name}    ·    {info}")
            item.setData(Qt.ItemDataRole.UserRole, name)
            if c:
                item.setToolTip(i18n.text("Sources · ") + ", ".join(c.sources))
            item.setCheckState(
                Qt.CheckState.Checked
                if name in self.styles
                else Qt.CheckState.Unchecked
            )
            self.styles.setdefault(name, Track(name, COLORS[i % len(COLORS)]))
            self.items.addItem(item)
        search.textChanged.connect(self.narrow)
        row = QHBoxLayout()
        self.color = QPushButton(i18n.text("Color..."))
        self.color.clicked.connect(self.pick_color)
        self.hidden = QCheckBox(i18n.text("Hide"))
        self.separate = QCheckBox(i18n.text("Separate track"))
        for control in (self.color, self.hidden, self.separate):
            row.addWidget(control)
        layout.addLayout(row)
        scale = QHBoxLayout()
        self.manual = QCheckBox(i18n.text("Fixed scale"))
        scale.addWidget(self.manual)
        self.low, self.high = QDoubleSpinBox(), QDoubleSpinBox()
        for box, title in ((self.low, "Min  "), (self.high, "Max  ")):
            box.setDecimals(5)
            box.setRange(-1e12, 1e12)
            box.setPrefix(title)
            self.manual.toggled.connect(box.setEnabled)
            scale.addWidget(box)
        layout.addLayout(scale)
        self.hint = QLabel(
            i18n.text("Select 1 to 8 channels. Drag rows to reorder them.")
        )
        layout.addWidget(self.hint)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.items.currentItemChanged.connect(self.select)
        self.items.setCurrentRow(0)

    def narrow(self, text):
        for i in range(self.items.count()):
            item = self.items.item(i)
            item.setHidden(text.casefold() not in item.text().casefold())

    def pick_color(self):
        chosen = QColorDialog.getColor(QColor(self.current_color), self)
        if chosen.isValid():
            self.set_color(chosen.name())

    def set_color(self, color):
        self.current_color = color
        self.color.setText(i18n.text("Color  ") + color)
        self.color.setStyleSheet(f"border-bottom: 4px solid {color}")

    def store(self, item):
        if item is None:
            return
        name = item.data(Qt.ItemDataRole.UserRole)
        manual = self.manual.isChecked()
        self.invalid.pop(name, None)
        if manual and self.low.value() >= self.high.value():
            self.invalid[name] = (self.low.value(), self.high.value())
            manual = False
        self.styles[name] = Track(
            name,
            self.current_color,
            self.hidden.isChecked(),
            self.separate.isChecked(),
            self.low.value() if manual else None,
            self.high.value() if manual else None,
        )

    def select(self, current, previous):
        self.store(previous)
        if current is None:
            return
        t = self.styles[current.data(Qt.ItemDataRole.UserRole)]
        self.set_color(t.color)
        self.hidden.setChecked(t.hidden)
        self.separate.setChecked(t.separate)
        manual = t.low is not None or t.name in self.invalid
        self.manual.setChecked(manual)
        self.low.setValue(t.low if t.low is not None else -1)
        self.high.setValue(t.high if t.high is not None else 1)
        if t.name in self.invalid:
            lo, hi = self.invalid[t.name]
            self.low.setValue(lo)
            self.high.setValue(hi)
        for box in (self.low, self.high):
            box.setEnabled(manual)

    def accept(self):
        self.store(self.items.currentItem())
        chosen = [
            self.styles[item.data(Qt.ItemDataRole.UserRole)]
            for i in range(self.items.count())
            if (item := self.items.item(i)).checkState() == Qt.CheckState.Checked
        ]
        if not 1 <= len(chosen) <= 8 or all(t.hidden for t in chosen):
            self.hint.setText(
                i18n.text(
                    "{0} selected channels. Choose 1 to 8 channels including one visible."
                ).format(f"{len(chosen)}")
            )
            return
        for track in chosen:
            if track.name in self.invalid:
                self.hint.setText(
                    i18n.text(
                        "{0} · The minimum must be less than the maximum."
                    ).format(f"{track.name}")
                )
                return
        self.result_tracks = chosen
        super().accept()
