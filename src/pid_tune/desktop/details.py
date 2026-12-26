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

from ..analysis.explorer import HELD, Traces
from ..analysis.navigation import channel_hz, missing_ranges


class Coverage(QDialog):
    def __init__(self, parent, data: Traces, start: int, end: int):
        super().__init__(parent)
        self.setWindowTitle("Disponibilité sur la plage affichée")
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
            QLabel("Double-cliquez sur une plage pour la situer dans les courbes.")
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
        cadence = f"{hz:g} Hz" if hz and data.by_time else "indéterminée"
        if channel.operation == "band":
            cadence = "puissance maintenue sur la moitié de la fenêtre (≈ 125 ms)"
        if name in HELD:
            cadence = "état maintenu · cadence source inconnue"
        self.info.setText(
            f"Sources · {', '.join(channel.sources)}  |  {channel.unit}\n"
            f"Cadence sur la plage · {cadence}  |  {b - a - missing} / {b - a} valeurs présentes\n"
            f"{len(holes)} plages sans valeur  ·  {len(cuts)} interruptions entre trames"
        )
        self.rows.clear()
        for left, right in holes[:500]:
            self.add_row("Sans valeur", int(left), int(right) - 1)
        for cut in cuts[:500]:
            self.add_row("Interruption", int(cut) - 1, int(cut))
        if max(len(holes), len(cuts)) > 500:
            self.rows.addItem(
                "500 premières plages par catégorie · resserrez la sélection"
            )

    def add_row(self, label: str, left: int, right: int):
        t = self.data.time
        item = QListWidgetItem(
            f"{label}  ·  trames {left} à {right}  ·  {t[left] / 1e6:.6f} à {t[right] / 1e6:.6f} s"
        )
        item.setData(
            Qt.ItemDataRole.UserRole, (max(0, left - 10), min(len(t), right + 11))
        )
        self.rows.addItem(item)
