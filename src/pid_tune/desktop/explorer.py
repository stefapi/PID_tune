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

from pid_tune import i18n

from ..analysis.explorer import Traces, catalogue, sensitive
from ..analysis.navigation import Selection
from ..storage.profiles import rpm_view
from .details import Coverage
from .plot import Plot
from .timeline import Overview
from .views import ChannelDialog, Track, load_views, save_views, tracks, write_settings

PRESETS = (
    i18n.text("PID tracking"),
    i18n.text("Contributions"),
    i18n.text("Motors"),
    i18n.text("Filtering"),
    i18n.text("Radio"),
    i18n.text("Power supply"),
    i18n.text("Custom"),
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
    return i18n.text("{0} · session {1}").format(
        f"{session.get('file', i18n.text('Log'))}", f"{session.get('index', '—')}"
    )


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
            self.result = i18n.text("{0} Frames exported in {1}").format(
                f"{count}", f"{self.path.name}"
            )
        except InterruptedError:
            self.result = i18n.text("Export cancelled")
        except PermissionError:
            self.result = i18n.text(
                "Unable to write · {0} · check file permissions and close the file if it is open."
            ).format(f"{self.path.name}")
        except (OSError, ValueError) as exc:
            self.result = i18n.text("Export failed · {0}").format(f"{exc}")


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
        models = QPushButton(i18n.text("Models"))
        menu = QMenu(models)
        self.save_action = menu.addAction(
            i18n.text("Save As..."),
            lambda: self.manage_model("save"),
        )
        self.rename_action = menu.addAction(
            i18n.text("Rename..."), lambda: self.manage_model("rename")
        )
        self.delete_action = menu.addAction(
            i18n.text("Delete..."), lambda: self.manage_model("delete")
        )
        models.setMenu(menu)
        self.axis = QComboBox()
        self.axis.addItems(
            [
                i18n.text("Roll"),
                i18n.text("Pitch"),
                i18n.text("Yaw"),
            ]
        )
        self.view.currentIndexChanged.connect(self.refresh)
        self.axis.currentIndexChanged.connect(self.refresh)
        choose = QPushButton(i18n.text("Channels..."))
        choose.clicked.connect(self.choose)
        reset = QPushButton(i18n.text("Whole flight"))
        self.csv = QPushButton(i18n.text("Export CSV..."))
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
        self.apply = QPushButton(i18n.text("Fit to view"))
        self.apply.clicked.connect(self.apply_range)
        self.between = QPushButton(i18n.text("Between A and B"))
        self.between.clicked.connect(self.pin_range)
        for control in (self.begin, self.span, self.apply, self.between):
            limits.addWidget(control)
        self.tools = QPushButton(i18n.text("Benchmarks"))
        menu = QMenu(self.tools)
        self.details_action = menu.addAction(
            i18n.text("Sample rate and gaps…"),
            self.inspect_channels,
        )
        menu.addAction(
            i18n.text("Previous segment"),
            lambda: self.step_segment(-1),
        )
        menu.addAction(i18n.text("Next segment"), lambda: self.step_segment(1))
        menu.addSeparator()
        menu.addAction(i18n.text("Copy Reference"), self.copy_reference)
        menu.addAction(
            i18n.text("Open the copied reference"),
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
                i18n.text("Reference copied · file, session, axis, channels and range")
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
                    self.view.addItem(i18n.text("Reference", context="explorer"))
                self.view.setCurrentIndex(self.view.count() - 1)
        if previous != (self.view.currentIndex(), self.layout_tracks()):
            self.refresh()
        if not self.plot.traces:
            return
        self.plot.pins = list(ref.pins)
        self.plot.set_range(ref.start, ref.end)
        if all(name in self.plot.traces.channels for name in ref.signals):
            self.message.setText(i18n.text("Restored range and sliders"))

    def update_actions(self):
        named = bool(self.view.currentData())
        self.save_action.setText(
            i18n.text("Duplicate...") if named else i18n.text("Save As...")
        )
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
                        self.message.setText(i18n.text("Limit of session reached"))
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
            self.message.setText(
                i18n.text("Choose a unique name from 1 to 48 characters.")
            )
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
            self.message.setText(i18n.text("Unable to write models."))
            return
        self.views = updated
        self.fill_models(name)

    def dialog_current(self, data: Traces | None) -> bool:
        if self.plot.traces is data:
            return True
        self.message.setText(i18n.text("The view has changed · operation cancelled"))
        return False

    def manage_model(self, action: str):
        data = self.plot.traces
        current = self.view.currentData() or ""
        if action == "delete":
            if QMessageBox.question(
                self, i18n.text("Delete this template?"), current
            ) == QMessageBox.StandardButton.Yes and self.dialog_current(data):
                self.change_model(action)
            return
        initial = (
            current
            if action == "rename"
            else current + i18n.text(" (copy)")
            if current
            else ""
        )
        name, ok = QInputDialog.getText(
            self,
            i18n.text("Model of curves"),
            i18n.text("Model name"),
            text=initial,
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
                    i18n.text("Unable to write · previous view is kept")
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
            self.message.setText(
                i18n.text("Reading the impossible cache · {0}").format(f"{exc}")
            )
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
        self.begin.setPrefix(i18n.text("Start  "))
        self.span.setPrefix(
            i18n.text("Duration  ") if data.by_time else i18n.text("Number  ")
        )
        self.begin.setSuffix(" s" if data.by_time else i18n.text(" frame"))
        self.span.setSuffix(" ms" if data.by_time else i18n.text(" frames"))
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
                notes.append(
                    i18n.text("{0} poles · {1}").format(
                        f"{self.rpm_session['rpm_poles']}", f"{view}"
                    )
                )
            if error := self.rpm_session.get("rpm_error"):
                notes.append(
                    i18n.text("Log records · library not available · {0}").format(
                        f"{error}"
                    )
                )
        partial = [k for k in data.channels if re.fullmatch(r"sum[PIDF]{1,3}\[\d\]", k)]
        if partial:
            notes.append(i18n.text("Partial sum · ") + ", ".join(partial))
        missing = [k for k in names if k not in data.channels]
        if "power" in missing:
            missing.remove("power")
            notes.append(
                i18n.text(
                    "Power not available · V voltage, A current and valid clock required"
                )
            )
        if missing:
            notes.append(i18n.text("Absent · ") + ", ".join(missing))
        self.message.setText(
            "   ·   ".join(notes)
            or i18n.text("Zoom wheel · Slide to frame · Right click to move")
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
                self.message.setText(i18n.text("No frames on this range"))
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
            (i18n.text("Native beginning · {0} µs").format(f"{self.plot.start}"))
            if data.by_time
            else i18n.text("Frame number")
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
            (
                i18n.text("{0}  {1} s · frame {2}").format(
                    f"{label}",
                    f"{(int(data.time[i]) - int(data.time[0])) / 1000000.0:.6f}",
                    f"{i}",
                )
            )
            if data.by_time
            else (i18n.text("{0} · frame {1}").format(f"{label}", f"{i}"))
            for label, i in zip("AB", self.plot.pins)
        ]
        self.between.setEnabled(len(markers) == 2)
        if len(markers) == 2:
            x, y = self.plot.pins
            markers.append(
                f"Δ {abs(int(data.time[x]) - int(data.time[y])) / 1000:.3f} ms"
                if data.by_time
                else (i18n.text("Δ {0} frames").format(f"{abs(x - y)}"))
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
            (i18n.text("{0} Frames ·   ").format(f"{b - a:,}")).replace(",", " ")
            + (
                "   ·   ".join(markers)
                or i18n.text("Click on two points to place sliders A and B")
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
            self.message.setText(i18n.text("No exportable signal in this selection"))
            return
        a, b = data.interval(start, end)
        preview = (
            i18n.text(
                "{0} · frames {1} to {2}\n{3} native frames · {4} columns\nNative and relative time in µs\n"
            ).format(
                f"{export_source(data)}",
                f"{a}",
                f"{b - 1}",
                f"{b - a}",
                f"{len(names) + 2}",
            )
        ) + ", ".join(f"{name} [{data.channels[name].unit}]" for name in names)
        if len(names) != len(data.channels):
            preview += i18n.text("\nSensitive fields are excluded.")
        if (
            QMessageBox.question(
                self,
                i18n.text("Export the displayed range?"),
                preview,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            i18n.text("Export range"),
            i18n.text("flight.csv"),
            "CSV (*.csv)",
        )
        if path:
            self.start_export(data, start, end, Path(path))

    def start_export(self, data: Traces, start: int, end: int, path: Path):
        self.csv.setText(i18n.text("Cancel CSV"))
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
        self.csv.setText(i18n.text("Export CSV..."))
        self.update_range()
        self.exported.emit()
