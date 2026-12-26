"""Flight Explorer tab and native CSV export."""

import re
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..analysis.explorer import Traces, catalogue, sensitive
from .plot import Plot

PRESETS = (
    "Suivi PID",
    "Contributions",
    "Moteurs",
    "Filtrage",
    "Radio",
    "Alimentation",
    "Personnalisée",
)


def preset(session: dict, mode: int, axis: int) -> list[str]:
    catalog = catalogue(session)
    if mode == 0:
        return [f"{k}[{axis}]" for k in ("setpoint", "gyroADC", "error")]
    if mode == 1:
        return [f"axis{t}[{axis}]" for t in "PIDF"] + [
            k for k in catalog if re.fullmatch(rf"sum[PIDF]+\[{axis}\]", k)
        ]
    if mode == 2:
        motors = [k for k in catalog if re.fullmatch(r"motor\[\d+\]", k)]
        return motors or ["motor[0]"]
    if mode == 3:
        return [f"{k}[{axis}]" for k in ("gyroUnfilt", "gyroADC", "axisD")]
    if mode == 4:
        return [
            f"rcCommand[{axis}]",
            f"setpoint[{axis}]",
            "rcCommand[3]",
            "setpoint[3]",
        ]
    return ["vbatLatest", "amperageLatest"]


class ExportThread(QThread):
    def __init__(self, plot: Plot, path: Path):
        super().__init__()
        self.data = plot.traces
        self.start_us = plot.start
        self.end_us = plot.end
        self.path = path
        self.result = ""

    def run(self):
        try:
            assert self.data
            count = self.data.export(
                self.path, self.start_us, self.end_us, self.isInterruptionRequested
            )
            self.result = f"{count} trames exportées dans {self.path.name}"
        except (OSError, ValueError) as exc:
            self.result = str(exc)


class Explorer(QWidget):
    exported = Signal()

    def __init__(self, cache: Path):
        super().__init__()
        self.cache = cache
        self.session: dict = {}
        self.pending = False
        self.writer: ExportThread | None = None
        self.settings = QSettings(
            str(cache / "explorer.ini"), QSettings.Format.IniFormat
        )
        saved = self.settings.value("channels", ["gyroADC[0]"], type=list)
        self.custom = (
            [k for k in saved if isinstance(k, str)][:8]
            if isinstance(saved, list)
            else ["gyroADC[0]"]
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 10, 0, 0)
        bar = QHBoxLayout()
        self.view = QComboBox()
        self.view.addItems(PRESETS)
        self.axis = QComboBox()
        self.axis.addItems(["Roulis", "Tangage", "Lacet"])
        self.view.currentIndexChanged.connect(self.refresh)
        self.axis.currentIndexChanged.connect(self.refresh)
        choose = QPushButton("Canaux…")
        choose.clicked.connect(self.choose)
        reset = QPushButton("Vol entier")
        self.csv = QPushButton("Exporter CSV…")
        self.csv.clicked.connect(self.export)
        for w in (self.view, self.axis, choose, reset, self.csv):
            bar.addWidget(w)
        layout.addLayout(bar)
        self.plot = Plot()
        reset.clicked.connect(self.plot.reset)
        self.plot.changed.connect(self.update_range)
        layout.addWidget(self.plot, 1)
        self.readout = QLabel()
        self.readout.setObjectName("muted")
        self.readout.setTextFormat(Qt.TextFormat.PlainText)
        self.readout.setWordWrap(True)
        layout.addWidget(self.readout)
        limits = QHBoxLayout()
        self.begin = QDoubleSpinBox()
        self.span = QDoubleSpinBox()
        self.begin.setKeyboardTracking(False)
        self.span.setKeyboardTracking(False)
        self.apply = QPushButton("Cadrer")
        self.apply.clicked.connect(self.apply_range)
        self.between = QPushButton("Entre A et B")
        self.between.clicked.connect(self.pin_range)
        for control in (self.begin, self.span, self.apply, self.between):
            limits.addWidget(control)
        layout.addLayout(limits)
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.message.setObjectName("eyebrow")
        layout.addWidget(self.message)

    def bind(self, session: dict):
        self.session = session
        self.pending = bool(session)
        self.plot.traces = None
        self.plot.background = None
        if self.isVisible():
            self.refresh()

    def showEvent(self, event):
        if self.pending:
            self.refresh()

    def selection(self) -> list[str]:
        if self.view.currentIndex() == 6:
            return self.custom
        return preset(self.session, self.view.currentIndex(), self.axis.currentIndex())

    def refresh(self):
        if not self.session:
            return
        self.axis.setEnabled(self.view.currentIndex() in (0, 1, 3, 4))
        names = self.selection()
        try:
            data = Traces(self.cache / self.session["arrow"], self.session, names)
        except (OSError, ValueError, KeyError) as exc:
            self.message.setText(f"Lecture du cache impossible · {exc}")
            self.plot.traces = None
            self.plot.update()
            self.csv.setEnabled(self.writer is not None)
            return
        reset = self.pending or self.plot.traces is None
        self.pending = False
        self.begin.setDecimals(6 if data.by_time else 0)
        self.span.setDecimals(3 if data.by_time else 0)
        self.begin.setPrefix("Début  ")
        self.span.setPrefix("Durée  " if data.by_time else "Nombre  ")
        self.begin.setSuffix(" s" if data.by_time else " trame")
        self.span.setSuffix(" ms" if data.by_time else " trames")
        self.begin.setRange(
            data.x[0] / (1e6 if data.by_time else 1),
            data.x[-1] / (1e6 if data.by_time else 1),
        )
        self.span.setRange(
            0.001 if data.by_time else 1,
            (data.x[-1] - data.x[0] + 1) / (1000 if data.by_time else 1),
        )
        self.plot.display(data, reset)
        missing = [k for k in names if k not in data.channels]
        self.message.setText(
            "Absents · " + ", ".join(missing)
            if missing
            else "Molette pour zoomer   ·   Glisser pour cadrer   ·   Clic droit pour déplacer"
        )

    def apply_range(self):
        data = self.plot.traces
        if data:
            start = round(self.begin.value() * (1e6 if data.by_time else 1))
            end = start + round(self.span.value() * (1000 if data.by_time else 1))
            a, b = data.interval(start, end)
            if a == b:
                self.message.setText("Aucune trame dans cette plage")
                return
            self.plot.set_range(start, min(end, int(data.x[-1]) + 1))

    def pin_range(self):
        data = self.plot.traces
        if data and len(self.plot.pins) == 2:
            a, b = sorted(self.plot.pins)
            self.plot.set_range(int(data.x[a]), int(data.x[b]) + 1)

    def update_range(self):
        data = self.plot.traces
        if not data:
            return
        self.begin.setValue(self.plot.start / (1e6 if data.by_time else 1))
        self.span.setValue(
            (self.plot.end - self.plot.start) / (1000 if data.by_time else 1)
        )
        a, b = data.interval(self.plot.start, self.plot.end)
        markers = [
            f"{label}  {data.time[i] / 1e6:.6f} s"
            for label, i in zip("AB", self.plot.pins)
        ]
        self.between.setEnabled(len(markers) == 2)
        if len(markers) == 2:
            x, y = self.plot.pins
            markers.append(
                f"Δ {abs(int(data.time[x]) - int(data.time[y])) / 1000:.3f} ms"
            )
        self.readout.setText(
            f"{b - a:,} trames   ·   ".replace(",", " ")
            + (
                "   ·   ".join(markers)
                or "Cliquez sur deux points pour poser les curseurs A et B"
            )
        )
        self.csv.setEnabled(
            bool(self.writer) or any(not sensitive(k) for k in data.channels)
        )

    def choose(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Canaux de la vue personnalisée")
        dialog.resize(510, 500)
        layout = QVBoxLayout(dialog)
        search = QLineEdit()
        search.setPlaceholderText("Rechercher un signal ou une unité")
        layout.addWidget(search)
        items = QListWidget()
        layout.addWidget(items)
        signals = catalogue(self.session)
        chosen = self.selection()
        for name in dict.fromkeys([*chosen, *signals]):
            if name == "time":
                continue
            c = signals.get(name)
            info = "absent"
            if c:
                source = (
                    "calculé"
                    if c.operation != "native"
                    else "normalisé"
                    if self.session["fields"][name]["raw_scale"] != "1"
                    else "enregistré"
                )
                info = f"{c.unit}   ·   {source}"
            item = QListWidgetItem(f"{name}    ·    {info}")
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setCheckState(
                Qt.CheckState.Checked if name in chosen else Qt.CheckState.Unchecked
            )
            items.addItem(item)

        def narrow(text: str):
            for i in range(items.count()):
                item = items.item(i)
                item.setHidden(text.casefold() not in item.text().casefold())

        search.textChanged.connect(narrow)
        hint = QLabel(
            "Choisissez de 1 à 8 canaux. Cette vue sera mémorisée localement."
        )
        layout.addWidget(hint)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        layout.addWidget(buttons)

        def accept():
            names = [
                items.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(items.count())
                if items.item(i).checkState() == Qt.CheckState.Checked
            ]
            if not 1 <= len(names) <= 8:
                hint.setText(
                    f"{len(names)} canaux sélectionnés. Choisissez de 1 à 8 canaux."
                )
                return
            self.custom = names
            self.settings.setValue("channels", names)
            self.settings.sync()
            dialog.accept()

        buttons.accepted.connect(accept)
        buttons.rejected.connect(dialog.reject)
        if dialog.exec():
            if self.view.currentIndex() == 6:
                self.refresh()
            else:
                self.view.setCurrentIndex(6)
        dialog.deleteLater()

    def export(self):
        if self.writer:
            self.writer.requestInterruption()
            return
        data = self.plot.traces
        if not data:
            return
        names = [k for k in data.channels if not sensitive(k)]
        a, b = data.interval(self.plot.start, self.plot.end)
        preview = (
            f"{b - a} trames natives · {len(names) + 2} colonnes\nTemps natif et relatif en µs\n"
            + ", ".join(names)
        )
        if len(names) != len(data.channels):
            preview += "\nLes champs sensibles sont exclus."
        if (
            QMessageBox.question(self, "Exporter la plage affichée ?", preview)
            != QMessageBox.StandardButton.Yes
        ):
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Exporter la plage", "vol.csv", "CSV (*.csv)"
        )
        if path:
            self.csv.setText("Annuler CSV")
            self.writer = ExportThread(self.plot, Path(path))
            self.writer.finished.connect(self.finished)
            self.writer.start()

    def finished(self):
        assert self.writer
        self.message.setText(self.writer.result)
        self.writer.deleteLater()
        self.writer = None
        self.csv.setText("Exporter CSV…")
        self.update_range()
        self.exported.emit()
