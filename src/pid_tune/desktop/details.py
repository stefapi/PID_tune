"""Inspect native channel coverage on the displayed interval."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from pid_tune import i18n

from ..analysis.explorer import HELD, Traces
from ..analysis.navigation import channel_hz, missing_ranges


class Coverage(QDialog):
    def __init__(self, parent, data: Traces, start: int, end: int):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Availability on the posted range"))
        self.resize(620, 380)
        self.data = data
        self.start, self.end = start, end
        self.target: tuple[int, int] | None = None
        layout = QVBoxLayout(self)
        self.names = QComboBox()
        self.names.addItems(list(data.channels))
        layout.addWidget(self.names)
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.rows = QListWidget()
        layout.addWidget(self.rows)
        layout.addWidget(
            QLabel(i18n.text("Double-click on a range to locate it in curves."))
        )
        self.rows.itemActivated.connect(self.open_range)
        self.names.currentTextChanged.connect(self.describe)
        self.describe(self.names.currentText())

    def open_range(self, item):
        self.target = item.data(Qt.ItemDataRole.UserRole)
        self.accept()

    def describe(self, name: str):
        data = self.data
        channel = data.channels[name]
        a, b = data.interval(self.start, self.end)
        holes = missing_ranges(data, name, self.start, self.end)
        missing = int((holes[:, 1] - holes[:, 0]).sum())
        cuts = data.cuts[
            data.cuts.searchsorted(a, side="right") : data.cuts.searchsorted(b)
        ]
        hz = channel_hz(data, name, self.start, self.end)
        cadence = f"{hz:g} Hz" if hz and data.by_time else i18n.text("Not known")
        if channel.operation == "band":
            cadence = i18n.text("power held for half a window (≈ 125 ms)")
        if name in HELD:
            cadence = i18n.text("maintained condition · unknown source rate")
        self.info.setText(
            i18n.text(
                "Sources · {0}  |  {1}\nRange sample rate · {2}  |  {3} / {4} present values\n{5} ranges without data ·  {6} interruptions between frames"
            ).format(
                f"{', '.join(channel.sources)}",
                f"{channel.unit}",
                f"{cadence}",
                f"{b - a - missing}",
                f"{b - a}",
                f"{len(holes)}",
                f"{len(cuts)}",
            )
        )
        self.rows.clear()
        for left, right in holes[:500]:
            self.add_row(i18n.text("No value"), int(left), int(right) - 1)
        for cut in cuts[:500]:
            self.add_row(i18n.text("Interruption"), int(cut) - 1, int(cut))
        if max(len(holes), len(cuts)) > 500:
            self.rows.addItem(
                i18n.text("500 first ranges per category · Close selection")
            )

    def add_row(self, label: str, left: int, right: int):
        t = self.data.time
        item = QListWidgetItem(
            i18n.text("{0}  · frames {1} to {2}  ·  {3} to {4} s").format(
                f"{label}",
                f"{left}",
                f"{right}",
                f"{t[left] / 1000000.0:.6f}",
                f"{t[right] / 1000000.0:.6f}",
            )
        )
        item.setData(
            Qt.ItemDataRole.UserRole, (max(0, left - 10), min(len(t), right + 11))
        )
        self.rows.addItem(item)
