"""Guided, descriptive comparison of repeated settings across sessions."""

import sqlite3

from PySide6.QtCore import QSignalBlocker, Qt, QThread
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..analysis.sweeps import SLIDERS, blockers, changes, collect, compare, presets
from ..storage.profiles import live_flights
from .maneuvers import number, table
from .response import label
from .stop_response import fill
from .witnesses import AXIS_NAMES


class Worker(QThread):
    def __init__(self, cache, sessions):
        super().__init__()
        self.cache = cache
        self.sessions = sessions
        self.samples = []
        self.error = ""

    def run(self):
        try:
            self.samples = collect(
                self.cache,
                live_flights(self.cache, self.sessions),
                self.isInterruptionRequested,
            )
        except InterruptedError:
            self.error = i18n.text("Comparison cancelled")
        except (ValueError, KeyError, OSError, sqlite3.Error) as exc:
            self.error = str(exc)


def name(row):
    s = row.session
    return f"{s['file']} #{s['index']} · {row.mode.upper()}"


def display(value, digits=2):
    return i18n.decimal(number(value, digits))


def render(grid, headers, rows):
    grid.setColumnCount(len(headers))
    grid.horizontalHeader().setSectionResizeMode(
        grid.horizontalHeader().ResizeMode.ResizeToContents
    )
    grid.setHorizontalHeaderLabels(headers)
    fill(grid, rows)
    grid.resizeColumnsToContents()


class SweepDialog(QDialog):
    def __init__(self, parent, cache, sessions):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Tuning sweeps"))
        self.resize(1060, 620)
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.series = QComboBox()
        self.series.addItem(i18n.text("Manual selection"), [])
        self.series.currentIndexChanged.connect(self.choose)
        controls.addWidget(self.series, 1)
        self.axis = QComboBox()
        for key, text in AXIS_NAMES.items():
            self.axis.addItem(text, key)
        self.axis.currentIndexChanged.connect(self.draw)
        controls.addWidget(self.axis)
        self.summary = label()
        self.summary.setText(i18n.text("Calculation in progress"))
        layout.addWidget(self.summary)
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        self.list = QListWidget()
        self.list.itemChanged.connect(self.manual)
        body.addWidget(self.list, 1)
        tabs = QTabWidget()
        self.tabs = tabs
        body.addWidget(tabs, 3)
        self.scores = table([])
        self.classes = table([])
        self.settings = table([])
        tabs.addTab(self.scores, i18n.text("RMS error"))
        detail = QWidget()
        column = QVBoxLayout(detail)
        column.setContentsMargins(0, 0, 0, 0)
        self.effort = table([])
        self.effort.verticalHeader().show()
        column.addWidget(self.effort)
        help_text = label()
        help_text.setText(
            i18n.text(
                "Per session, throttle ≥ 15 %. Compare RMS before and after alignment on identical frames. Apparent delay is not hardware latency. Repeat each setting in alternating order at similar voltage."
            )
        )
        column.addWidget(help_text)
        tabs.addTab(detail, i18n.text("Delay and effort"))
        tabs.addTab(self.classes, i18n.text("Shared classes"))
        tabs.addTab(self.settings, i18n.text("Settings"))
        self.warning = label()
        self.warning.setStyleSheet("color:#ffc174")
        layout.addWidget(self.warning)
        note = label()
        note.setText(
            i18n.text(
                "Each shared class has equal weight. Windows from one flight are not independent trials. Check that the flights are from the same drone."
            )
        )
        layout.addWidget(note)
        close = QPushButton(i18n.text("Close"))
        close.clicked.connect(self.reject)
        layout.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
        self.samples = []
        self.controls = [None]
        self.worker: Worker | None = Worker(cache, sessions)
        self.worker.finished.connect(self.ready)
        self.worker.start()

    def done(self, result):
        if self.worker:
            self.worker.requestInterruption()
            self.worker.wait()
            self.worker.deleteLater()
            self.worker = None
        super().done(result)

    def ready(self):
        job = self.worker
        if not job or self.sender() is not job:
            return
        self.worker = None
        job.deleteLater()
        self.samples = job.samples
        if not self.samples:
            self.summary.setText(job.error or i18n.text("No valid window"))
            return
        with QSignalBlocker(self.list):
            for row in self.samples:
                item = QListWidgetItem(name(row))
                item.setToolTip(name(row))
                item.setCheckState(Qt.CheckState.Unchecked)
                self.list.addItem(item)
        for control, group in presets(self.samples):
            self.controls.append(control)
            values = [s.value(SLIDERS[control]) for s in group]
            self.series.addItem(
                f"{control} · {group[0].mode.upper()} · {values[0]}–{values[-1]} % · {len(group)}",
                group,
            )
        if self.series.count() > 1:
            self.series.setCurrentIndex(1)
        else:
            self.draw()

    def choose(self):
        group = self.series.currentData()
        with QSignalBlocker(self.list):
            for i, s in enumerate(self.samples):
                self.list.item(i).setCheckState(
                    Qt.CheckState.Checked if s in group else Qt.CheckState.Unchecked
                )
        self.draw()

    def manual(self):
        with QSignalBlocker(self.series):
            self.series.setCurrentIndex(0)
        self.draw()

    def draw(self):
        if self.worker or not self.samples:
            return
        samples = self.series.currentData() or [
            s
            for i, s in enumerate(self.samples)
            if self.list.item(i).checkState() == Qt.CheckState.Checked
        ]
        axis = self.axis.currentData()
        keys, rows = compare(samples, axis)
        changed, other = changes(samples)
        names = [name(s) for s in samples]
        messages = {
            "hardware": i18n.text("Different equipment"),
            "profile": i18n.text(
                "Different profiles. Check the associations in My drones."
            ),
            "mode": i18n.text("Different flight modes"),
            "battery": i18n.text("Battery voltage differs by more than 15 %."),
        }
        warnings = [messages[k] for k in blockers(samples)]
        if (
            len({k for _, k in changed}) > 1
            or len(other) > 1
            or any(k not in SLIDERS.values() for k in other)
        ):
            warnings.append(i18n.text("Several settings differ between flights."))
        if any(s.battery is None for s in samples):
            warnings.append(i18n.text("Battery") + " · " + i18n.text("Not available"))
        if not keys and len(samples) >= 2:
            warnings.append(i18n.text("Common conditions not established"))
        self.warning.setText("  ".join(warnings))
        self.summary.setText(
            i18n.text("Choose two separate sessions from the same drone.")
            if len(samples) < 2
            else f"{i18n.text('Shared classes')} · {len(keys)}   |   {i18n.text('Settings')} · "
            + (
                ", ".join([f"{AXIS_NAMES[a]} {k}" for a, k in changed] + other[:3])
                or "—"
            )
            + (f" (+{len(other) - 3})" if len(other) > 3 else "")
        )
        control = self.controls[self.series.currentIndex()]
        scores = []
        for i, s in enumerate(samples):
            counts, error, d = rows[i] if rows else ([], None, None)
            gains = s.gains(axis)
            scores.append(
                [
                    names[i],
                    *([f"{s.value(SLIDERS[control])} %"] if control else []),
                    "/".join(
                        str(gains.get(k)) if gains.get(k) is not None else "—"
                        for k in ("P", "I", "D", "FF")
                    ),
                    display(s.battery, 0),
                    f"{sum(counts)} / {sum(map(len, s.cells[axis].values()))}",
                    display(error),
                    display(d),
                ]
            )
        render(
            self.scores,
            [
                i18n.text("Flight"),
                *([control] if control else []),
                "P/I/D/FF",
                "VBAT · " + i18n.text("Raw value"),
                i18n.text("Matched / total windows"),
                i18n.text("RMS error") + " (%)",
                "D RMS",
            ],
            scores,
        )
        self.draw_effort(samples, axis, control)
        classes = []
        for j, (cmd, delta, gas) in enumerate(keys):
            classes.append(
                [
                    f"{50 * cmd}–{50 * (cmd + 1)}",
                    f"{10 * delta}–{10 * (delta + 1)}",
                    f"{10 * gas}–{10 * (gas + 1)}",
                    *[str(r[0][j]) for r in rows],
                ]
            )
        render(
            self.classes,
            [
                i18n.text("Setpoint") + " RMS (°/s)",
                "Δ 10 ms RMS (°/s)",
                i18n.text("Throttle") + " (%)",
                *names,
            ],
            classes,
        )
        settings = [
            [
                f"{AXIS_NAMES[a]} {k}",
                *[
                    str(s.gains(a).get(k)) if s.gains(a).get(k) is not None else "—"
                    for s in samples
                ],
            ]
            for a, k in changed
        ]
        for k in other:
            settings.append(
                [
                    k,
                    *[
                        s.session["parameters"].get(k, {}).get("raw") or "—"
                        for s in samples
                    ],
                ]
            )
        render(self.settings, [i18n.text("Parameter"), *names], settings)

    def draw_effort(self, samples, axis, control):
        labels = [
            i18n.text("Frames") + " · " + i18n.text("Full sample"),
            i18n.text("RMS error") + " (°/s · %)",
            i18n.text("Frames") + " · 0–150 ms",
            i18n.text("RMS before alignment") + " (°/s)",
            i18n.text("Apparent delay") + " (ms)",
            i18n.text("Residual RMS") + " (°/s · %)",
            i18n.text("Error energy reduction") + " (%)",
            "D RMS · " + i18n.text("Raw value"),
            "D 80–300 Hz · P50 / P95",
            i18n.text("Gyro") + " 80–300 Hz · P50 / P95 (°/s)",
            i18n.text("Windows") + " · D / " + i18n.text("Gyro"),
            i18n.text("Possible rebounds / complete stops"),
            i18n.text("Motor limit")
            + " · "
            + i18n.text("Low")
            + " / "
            + i18n.text("High")
            + " (%)",
        ]
        labels.append("VBAT · " + i18n.text("Raw value"))
        if control:
            labels.append(i18n.text("Files per setting"))
        names, columns = [], []
        for sample in samples:
            title = name(sample)
            if control:
                title = f"{control} {sample.value(SLIDERS[control])} % · {title}"
            names.append(title)
            e = sample.effort.get(axis)
            if e is None:
                columns.append(["—"] * len(labels))
                continue
            files = {
                row.session["sha256"]
                for row in samples
                if control
                and row.value(SLIDERS[control]) == sample.value(SLIDERS[control])
            }
            t = e.timing
            lag = display(t.lag_ms, 1) if t else "—"
            if t and t.at_limit:
                lag += " · " + i18n.text("Limit")
            if t and t.weak:
                lag += " · " + i18n.text("Weak input")
            columns.append(
                [
                    str(e.frames),
                    display(e.rms) + " · " + display(e.relative_pct, 1),
                    str(t.frames) if t else "—",
                    display(t.raw) if t else "—",
                    lag,
                    display(t.residual) + " · " + display(t.aligned_pct, 1)
                    if t and t.residual is not None
                    else "—",
                    display(t.reduction_pct, 1) if t else "—",
                    display(e.d_rms),
                    *[
                        display(b.median) + " / " + display(b.p95) if b else "—"
                        for b in (e.d_band, e.gyro_band)
                    ],
                    " / ".join(
                        str(b.count) if b else "—" for b in (e.d_band, e.gyro_band)
                    ),
                    f"{e.rebounds} / {e.complete}" if e.complete else "— / 0",
                    " / ".join(display(p) for p in e.motor_pct) if e.motor_pct else "—",
                    display(sample.battery, 0),
                    *([str(len(files))] if control else []),
                ]
            )
        render(self.effort, names, list(zip(*columns, strict=True)))
        self.effort.setVerticalHeaderLabels(labels)
