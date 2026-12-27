"""Flight Explorer tab and native CSV export."""

import math
import re
import sqlite3
from pathlib import Path

from PySide6.QtCore import QSettings, QSignalBlocker, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..analysis.explorer import Traces, catalogue, sensitive
from ..analysis.navigation import Selection
from ..storage.profiles import rpm_view
from .details import Coverage
from .plot import Plot
from .timeline import Overview
from .views import ChannelDialog, Track, load_views, save_views, tracks, write_settings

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
        rpm = [k for k in catalog if re.fullmatch(r"eRPM\[\d+\]", k)]
        extras = [
            k
            for k in ("motorMin", "motorMax", "motorMargin", "motorDelta[0,1]")
            if k in catalog
        ]
        return (motors + rpm + extras)[:8] or ["motor[0]"]
    if mode == 3:
        names = [
            f"{k}[{axis}]"
            for k in ("gyroUnfilt", "gyroADC", "axisD")
            if f"{k}[{axis}]" in catalog
        ]
        gyro = f"gyroADC[{axis}]"
        if (
            gyro in names
            and session["capabilities"]["clock_valid"]
            and (session.get("measured_hz") or 0) >= 180
        ):
            names.append(f"bandPower(20,90):{gyro}")
        return names or [gyro]
    if mode == 4:
        return [
            f"rcCommand[{axis}]",
            f"setpoint[{axis}]",
            "rcCommand[3]",
            "setpoint[3]",
            *(["rssi"] if "rssi" in catalog else []),
        ]
    return ["vbatLatest", "amperageLatest", "power"]


def export_source(data: Traces) -> str:
    session = data.session
    return f"{session.get('file', 'Journal')} · session {session.get('index', '—')}"


class ExportThread(QThread):
    def __init__(self, data: Traces, start: int, end: int, path: Path):
        super().__init__()
        self.data = data
        self.range_start = start
        self.range_end = end
        self.path = path
        self.result = ""

    def run(self):
        try:
            count = self.data.export(
                self.path,
                self.range_start,
                self.range_end,
                self.isInterruptionRequested,
            )
            self.result = f"{count} trames exportées dans {self.path.name}"
        except InterruptedError:
            self.result = "Export annulé"
        except PermissionError:
            self.result = f"Écriture impossible · {self.path.name} · vérifiez les droits et fermez le fichier s’il est ouvert."
        except (OSError, ValueError) as exc:
            self.result = f"Export impossible · {exc}"


class Explorer(QWidget):
    exported = Signal()
    positions_pending = Signal(bool)

    def __init__(self, cache: Path):
        super().__init__()
        self.cache = cache
        self.session: dict = {}
        self.rpm_session: dict = {}
        self.reference_tracks: list[Track] = []
        self.unsaved: dict[str, str] = {}
        self.pending = False
        self.writer: ExportThread | None = None
        self.settings = QSettings(
            str(cache / "explorer.ini"), QSettings.Format.IniFormat
        )
        self.views = load_views(self.settings)
        self.custom = [t.name for t in self.views[""]]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 10, 0, 0)
        bar = QHBoxLayout()
        self.view = QComboBox()
        self.view.addItems(PRESETS)
        self.view.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.view.setMinimumContentsLength(15)
        for name in sorted(filter(None, self.views), key=str.casefold):
            self.view.addItem("★ " + name, name)
        models = QPushButton("Modèles")
        menu = QMenu(models)
        self.save_action = menu.addAction(
            "Enregistrer sous…", lambda: self.manage_model("save")
        )
        self.rename_action = menu.addAction(
            "Renommer…", lambda: self.manage_model("rename")
        )
        self.delete_action = menu.addAction(
            "Supprimer…", lambda: self.manage_model("delete")
        )
        models.setMenu(menu)
        self.axis = QComboBox()
        self.axis.addItems(["Roulis", "Tangage", "Lacet"])
        self.view.currentIndexChanged.connect(self.refresh)
        self.axis.currentIndexChanged.connect(self.refresh)
        choose = QPushButton("Canaux…")
        choose.clicked.connect(self.choose)
        reset = QPushButton("Vol entier")
        self.csv = QPushButton("Exporter CSV…")
        self.csv.clicked.connect(self.export)
        for w in (self.view, self.axis, choose, models, reset, self.csv):
            bar.addWidget(w)
        layout.addLayout(bar)
        self.plot = Plot()
        reset.clicked.connect(self.plot.reset)
        self.plot.changed.connect(self.update_range)
        self.strip = Overview(compact=True)
        self.strip.selected.connect(self.show_frames)
        layout.addWidget(self.strip)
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
        self.tools = QPushButton("Repères")
        menu = QMenu(self.tools)
        self.details_action = menu.addAction(
            "Cadence et lacunes…", self.inspect_channels
        )
        menu.addAction("Segment précédent", lambda: self.step_segment(-1))
        menu.addAction("Segment suivant", lambda: self.step_segment(1))
        menu.addSeparator()
        menu.addAction("Copier la référence", self.copy_reference)
        menu.addAction(
            "Ouvrir la référence copiée",
            lambda: self.restore(QApplication.clipboard().text()),
        )
        self.tools.setMenu(menu)
        limits.addWidget(self.tools)
        layout.addLayout(limits)
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.message.setObjectName("eyebrow")
        layout.addWidget(self.message)

    def reference(self) -> str:
        data = self.plot.traces
        if not data or not self.session.get("sha256"):
            return ""
        return Selection(
            self.plot.start,
            self.plot.end,
            tuple(self.plot.pins),
            self.axis.currentIndex(),
            self.view.currentData() or self.view.currentText(),
            tuple(self.selection()),
        ).encode(data)

    def position_key(self):
        return f"positions/v1/{self.session['sha256']}/{self.session['offset']}"

    def remember(self) -> bool:
        if text := self.reference():
            self.unsaved[self.position_key()] = text
        if self.unsaved and write_settings(self.settings, self.unsaved):
            self.unsaved.clear()
        self.positions_pending.emit(bool(self.unsaved))
        return not self.unsaved

    def copy_reference(self):
        if text := self.reference():
            QApplication.clipboard().setText(text)
            self.message.setText(
                "Référence copiée · fichier, session, axe, canaux et plage"
            )

    def restore(self, text: str):
        data = self.plot.traces
        if not data:
            return
        try:
            ref = Selection.decode(text, data)
        except ValueError as exc:
            self.message.setText(str(exc))
            return
        previous = self.view.currentIndex(), self.layout_tracks()
        with QSignalBlocker(self.axis), QSignalBlocker(self.view):
            self.axis.setCurrentIndex(ref.axis)
            index = self.view.findData(ref.view)
            if index < 0 and ref.view in PRESETS:
                index = PRESETS.index(ref.view)
            if index >= 0:
                self.view.setCurrentIndex(index)
            if index < 0 or tuple(self.selection()) != ref.signals:
                # A renamed, edited or deleted model must not change the evidence.
                self.reference_tracks = tracks(list(ref.signals))
                if self.view.count() == len(PRESETS) + len(self.views) - 1:
                    self.view.addItem("Référence")
                self.view.setCurrentIndex(self.view.count() - 1)
        if previous != (self.view.currentIndex(), self.layout_tracks()):
            self.refresh()
        if not self.plot.traces:
            return
        self.plot.pins = list(ref.pins)
        self.plot.set_range(ref.start, ref.end)
        if all(name in self.plot.traces.channels for name in ref.signals):
            self.message.setText("Plage et curseurs restaurés")

    def update_actions(self):
        named = bool(self.view.currentData())
        self.save_action.setText("Dupliquer…" if named else "Enregistrer sous…")
        self.rename_action.setEnabled(named)
        self.delete_action.setEnabled(named)
        self.axis.setEnabled(self.view.currentIndex() in (0, 1, 3, 4))

    def show_frames(self, first: int, stop: int):
        data = self.plot.traces
        if data and 0 <= first < stop <= len(data.x):
            self.plot.set_range(int(data.x[first]), int(data.x[stop - 1]) + 1)

    def step_segment(self, direction: int):
        data = self.plot.traces
        if data:
            first, _ = data.interval(self.plot.start, self.plot.end)
            segments = self.session["flight_segments"]
            for i, seg in enumerate(segments):
                if seg["start"] <= first < seg["end"]:
                    if 0 <= i + direction < len(segments):
                        selected = segments[i + direction]
                        self.show_frames(selected["start"], selected["end"])
                    else:
                        self.message.setText("Limite de la session atteinte")
                    break

    def inspect_channels(self):
        data = self.plot.traces
        if data and data.channels:
            dialog = Coverage(self, data, self.plot.start, self.plot.end)
            if dialog.exec() and dialog.target and self.dialog_current(data):
                self.show_frames(*dialog.target)
            dialog.deleteLater()

    def bind(self, session: dict):
        self.remember()
        self.strip.session = session
        self.strip.selection = None
        self.strip.drag = None
        self.strip.update()
        self.session = session
        self.rpm_session = session
        try:
            self.rpm_session = rpm_view(self.cache, session)
        except (sqlite3.Error, ValueError, OSError) as exc:
            self.rpm_session = session | {"rpm_error": str(exc)}
        self.pending = bool(session)
        self.plot.traces = None
        self.plot.background = None
        if self.isVisible():
            self.refresh()

    def showEvent(self, event):
        if self.pending:
            self.refresh()

    def layout_tracks(self) -> list[Track]:
        index = self.view.currentIndex()
        if index >= len(PRESETS) and not self.view.currentData():
            return self.reference_tracks
        if index >= 6:
            return self.views[self.view.currentData() or ""]
        return tracks(
            preset(self.rpm_session or self.session, index, self.axis.currentIndex())
        )

    def selection(self) -> list[str]:
        return [t.name for t in self.layout_tracks() if not t.hidden]

    def fill_models(self, selected: str):
        with QSignalBlocker(self.view):
            while self.view.count() > len(PRESETS):
                self.view.removeItem(len(PRESETS))
            for name in sorted(filter(None, self.views), key=str.casefold):
                self.view.addItem("★ " + name, name)
            self.view.setCurrentIndex(self.view.findData(selected) if selected else 6)
        self.refresh()

    def change_model(self, action: str, name: str = ""):
        current = self.view.currentData() or ""
        name = name.strip()
        if action in ("rename", "delete") and not current:
            return
        if action != "delete" and (
            not name
            or len(name) > 48
            or any(
                key.casefold() == name.casefold()
                and (action != "rename" or key != current)
                for key in self.views
            )
        ):
            self.message.setText("Choisissez un nom unique de 1 à 48 caractères.")
            return
        updated = self.views.copy()
        if action == "delete":
            updated.pop(current)
            name = ""
        elif action == "rename":
            updated[name] = updated.pop(current)
        elif action == "save":
            updated[name] = self.layout_tracks()
        else:
            raise ValueError(action)
        if not save_views(self.settings, updated):
            self.message.setText("Écriture des modèles impossible.")
            return
        self.views = updated
        self.fill_models(name)

    def dialog_current(self, data: Traces | None) -> bool:
        if self.plot.traces is data:
            return True
        self.message.setText("La vue a changé · opération annulée")
        return False

    def manage_model(self, action: str):
        data = self.plot.traces
        current = self.view.currentData() or ""
        if action == "delete":
            if QMessageBox.question(
                self, "Supprimer ce modèle ?", current
            ) == QMessageBox.StandardButton.Yes and self.dialog_current(data):
                self.change_model(action)
            return
        initial = (
            current if action == "rename" else current + " (copie)" if current else ""
        )
        name, ok = QInputDialog.getText(
            self, "Modèle de courbes", "Nom du modèle", text=initial
        )
        if ok and self.dialog_current(data):
            self.change_model(action, name)

    def choose(self):
        data = self.plot.traces
        key = self.view.currentData() or ""
        dialog = ChannelDialog(
            self, self.rpm_session or self.session, self.layout_tracks()
        )
        if dialog.exec() and self.dialog_current(data):
            updated = {**self.views, key: dialog.result_tracks}
            if save_views(self.settings, updated):
                self.views = updated
                self.custom = [t.name for t in self.views[""]]
                self.fill_models(key)
            else:
                self.message.setText(
                    "Écriture impossible · la vue précédente est conservée"
                )
        dialog.deleteLater()

    def refresh(self):
        if not self.session:
            return
        self.update_actions()
        layout = self.layout_tracks()
        names = [t.name for t in layout if not t.hidden]
        try:
            data = Traces(self.cache / self.session["arrow"], self.rpm_session, names)
        except (OSError, ValueError, KeyError) as exc:
            self.message.setText(f"Lecture du cache impossible · {exc}")
            self.plot.traces = None
            self.tools.setEnabled(False)
            self.plot.update()
            self.csv.setEnabled(self.writer is not None)
            return
        first_load = self.pending
        self.tools.setEnabled(True)
        reset = self.pending or self.plot.traces is None
        self.pending = False
        self.begin.setDecimals(6 if data.by_time else 0)
        self.span.setDecimals(3 if data.by_time else 0)
        self.begin.setPrefix("Début  ")
        self.span.setPrefix("Durée  " if data.by_time else "Nombre  ")
        self.begin.setSuffix(" s" if data.by_time else " trame")
        self.span.setSuffix(" ms" if data.by_time else " trames")
        self.begin.setRange(
            0,
            (data.x[-1] - data.x[0]) / (1e6 if data.by_time else 1),
        )
        self.span.setRange(
            0.001 if data.by_time else 1,
            (data.x[-1] - data.x[0] + 1) / (1000 if data.by_time else 1),
        )
        self.plot.display(data, reset, layout)
        notes = []
        if any("motorHz[" in name for name in names):
            if view := self.rpm_session.get("rpm_origin"):
                notes.append(f"{self.rpm_session['rpm_poles']} pôles · {view}")
            if error := self.rpm_session.get("rpm_error"):
                notes.append(f"Pôles du journal · bibliothèque indisponible · {error}")
        partial = [k for k in data.channels if re.fullmatch(r"sum[PIDF]{1,3}\[\d\]", k)]
        if partial:
            notes.append("Somme partielle · " + ", ".join(partial))
        missing = [k for k in names if k not in data.channels]
        if "power" in missing:
            missing.remove("power")
            notes.append(
                "Puissance indisponible · tension en V, courant en A et horloge valide requis"
            )
        if missing:
            notes.append("Absents · " + ", ".join(missing))
        self.message.setText(
            "   ·   ".join(notes)
            or "Molette pour zoomer   ·   Glisser pour cadrer   ·   Clic droit pour déplacer"
        )

        if first_load and self.session.get("sha256"):
            key = self.position_key()
            text = self.unsaved.get(key) or self.settings.value(key, "")
            if isinstance(text, str) and text:
                self.restore(text)

    def apply_range(self):
        data = self.plot.traces
        if data:
            start = int(data.x[0]) + round(
                self.begin.value() * (1e6 if data.by_time else 1)
            )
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
        self.begin.setToolTip(
            f"Début natif · {self.plot.start} µs" if data.by_time else "Numéro de trame"
        )
        self.begin.setValue(
            (self.plot.start - int(data.x[0])) / (1e6 if data.by_time else 1)
        )
        self.span.setValue(
            (self.plot.end - self.plot.start) / (1000 if data.by_time else 1)
        )
        a, b = data.interval(self.plot.start, self.plot.end)
        self.strip.selection = (a, b)
        self.strip.update()
        self.details_action.setEnabled(bool(data.channels))
        markers = [
            f"{label}  {(int(data.time[i]) - int(data.time[0])) / 1e6:.6f} s · trame {i}"
            if data.by_time
            else f"{label} · trame {i}"
            for label, i in zip("AB", self.plot.pins)
        ]
        self.between.setEnabled(len(markers) == 2)
        if len(markers) == 2:
            x, y = self.plot.pins
            markers.append(
                f"Δ {abs(int(data.time[x]) - int(data.time[y])) / 1000:.3f} ms"
                if data.by_time
                else f"Δ {abs(x - y)} trames"
            )
            deltas = []
            for name, v in data.values.items():
                diff = float(v[y]) - float(v[x])
                if math.isfinite(diff):
                    deltas.append(f"{name}  {diff:+.5g} {data.channels[name].unit}")
            self.readout.setToolTip("B − A\n" + "\n".join(deltas))
            if deltas:
                markers.append("Δ " + deltas[0])
        else:
            self.readout.setToolTip("")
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

    def export(self):
        if self.writer:
            self.writer.requestInterruption()
            return
        data = self.plot.traces
        if not data:
            return
        # Modal dialogs run nested event loops. An import may replace the
        # active traces and range while either dialog is open.
        start, end = self.plot.start, self.plot.end
        names = [k for k in data.channels if not sensitive(k)]
        if not names:
            self.message.setText("Aucun signal exportable dans cette sélection")
            return
        a, b = data.interval(start, end)
        preview = (
            f"{export_source(data)} · trames {a} à {b - 1}\n"
            f"{b - a} trames natives · {len(names) + 2} colonnes\nTemps natif et relatif en µs\n"
            + ", ".join(f"{name} [{data.channels[name].unit}]" for name in names)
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
            self.start_export(data, start, end, Path(path))

    def start_export(self, data: Traces, start: int, end: int, path: Path):
        self.csv.setText("Annuler CSV")
        self.writer = ExportThread(data, start, end, path)
        self.writer.finished.connect(self.finished)
        self.writer.start()

    def finished(self):
        assert self.writer
        self.message.setText(
            f"{export_source(self.writer.data)} · {self.writer.result}"
        )
        self.writer.deleteLater()
        self.writer = None
        self.csv.setText("Exporter CSV…")
        self.update_range()
        self.exported.emit()
