"""Browse eligible control inputs and inspect explicit refusals."""

import sqlite3
from collections import Counter
from dataclasses import replace

import numpy as np
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from pid_tune import i18n

from ..analysis.paired_stops import HARD_REFUSALS
from ..analysis.witness_inputs import GRID_US
from ..analysis.witness_ranking import rank
from ..analysis.witnesses import LIMITS, load, source
from ..storage.annotations import exclude_pair, pair_exclusions
from ..storage.profiles import live_flights
from .configuration import ConfigurationDialog
from .maneuvers import table
from .paired_stops import PairDialog
from .response import label
from .series import COLORS, Curves, Series
from .stop_response import fill

AXIS_NAMES = {
    "roll": i18n.text("Roll"),
    "pitch": i18n.text("Pitch"),
    "yaw": i18n.text("Yaw"),
}
CRITERIA = {
    **AXIS_NAMES,
    "shape": i18n.text("Shape"),
    "peak": i18n.text("Peak"),
    "slope": i18n.text("Slope over 10 ms"),
    "gas": i18n.text("Throttle"),
    "motor_hz": i18n.text("Motor speed"),
    "cell_v": i18n.text("Voltage per cell"),
}
REASONS = {
    "pair_excluded": i18n.text("Pair removed"),
    **{
        "missing_" + axis: i18n.text("Setpoint unavailable · ") + name
        for axis, name in AXIS_NAMES.items()
    },
    "missing_inputs": i18n.text("Incomplete setpoints"),
    "overlap": i18n.text("Covering windows"),
    "machine": i18n.text("Machine to confirm"),
    "excluded": i18n.text("Excluded or misclassified"),
    "method": i18n.text("Conflicting profile"),
    "axis": i18n.text("Other axis"),
    "direction": i18n.text("Opposite direction"),
    "short": i18n.text("History less than 150 ms"),
    "unknown_gas": i18n.text("Unknown throttle"),
    "regime": i18n.text("Different throttle range"),
    "peak": i18n.text("Peak deviation"),
    "duration": i18n.text("Variance in duration"),
    "gas": i18n.text("Throttle deviation"),
    "clock": i18n.text("Invalid clock"),
    "no_acro": i18n.text("No free Acro range"),
    "no_commands": i18n.text("Setpoints unavailable"),
    "outside": i18n.text("No stop on this axis in the range"),
    "no_stops": i18n.text("No stop"),
}
REGIMES = {
    "low": i18n.text("low"),
    "held": i18n.text("held"),
    "variable": "variables",
    "unknown": i18n.text("unknown", context="witnesses"),
}


def title(session):
    return i18n.text("{0} · session {1} · {2} · {3}").format(
        f"{session['file']}",
        f"{session['index']}",
        f"{session.get('craft') or i18n.text('Unknown machine')}",
        f"{session.get('firmware') or i18n.text('Firmware unknown')}",
    )


class LoadWorker(QThread):
    loaded = Signal(object)

    def __init__(self, cache, sessions):
        super().__init__()
        self.cache = cache
        self.sessions = sessions
        self.errors = []

    def run(self):
        for session in self.sessions:
            try:
                self.loaded.emit(
                    load(self.cache, session, self.isInterruptionRequested)
                )
            except InterruptedError:
                break
            except (ValueError, OSError, sqlite3.Error, KeyError) as exc:
                self.errors.append(f"{session['file']} · {exc}")


class DistanceDialog(QDialog):
    def __init__(self, parent, origin, match):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Detail of classification · pre-stop setpoint"))
        self.resize(920, 700)
        layout = QVBoxLayout(self)
        b = match.comparison.candidate
        info = label()
        n = sum(p.used for p in match.components)
        info.setText(
            i18n.text(
                "Distance {0} · average of {1} Standardized deviations with equal weights. The smaller it is, the closer the entries are. Optional criteria must be known for the entire list."
            ).format(f"{match.distance:.5f}", f"{n}")
        )
        layout.addWidget(info)
        self.grid = table(
            [
                i18n.text("Criteria"),
                i18n.text("Measured deviation"),
                i18n.text("Normalized"),
                i18n.text("Contribution"),
            ]
        )
        lines = []
        for part in match.components:
            lines.append(
                [
                    CRITERIA[part.key],
                    f"{part.difference:.3f} {part.unit}"
                    if part.difference is not None
                    else i18n.text("Unknown"),
                    f"{part.normalized:.5f}" if part.normalized is not None else "—",
                    f"{part.normalized / n:.5f}"
                    if part.used
                    else i18n.text("Excluded", context="witnesses"),
                ]
            )
        fill(self.grid, lines)
        layout.addWidget(self.grid, 1)
        caption = label()
        caption.setText(
            i18n.text(
                "Source in turquoise · applicant in orange · main axis oriented in the direction of the maneuver, secondary axes signed in °/s, throttle in%. No gyro signal."
            )
        )
        layout.addWidget(caption)
        self.plot = Curves()
        names = [
            AXIS_NAMES[origin.identity.axis],
            *(
                name
                for axis, name in AXIS_NAMES.items()
                if axis != origin.identity.axis
            ),
            i18n.text("Throttle %"),
        ]
        self.plot.display(
            [
                Series(
                    GRID_US / 1000,
                    tuple(np.asarray(v) for v in stop.inputs.series),
                    COLORS[i],
                )
                for i, stop in enumerate((origin, b))
            ],
            names,
            "ms",
            "",
        )
        layout.addWidget(self.plot, 1)


class WitnessDialog(QDialog):
    pairs_changed = Signal()

    def __init__(
        self, parent, cache, session, event, sessions, *, ranges=None, axis=None
    ):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Find a similar maneuver · Free Acro"))
        self.resize(1100, 730)
        self.cache = cache
        self.session = session
        self.event = event
        self.ranges = ranges
        self.axis = axis
        self.worker = None
        self.pools = {}
        self.rows = []
        self.target = None
        self.others = []
        layout = QVBoxLayout(self)
        header = label()
        layout.addWidget(header)
        if ranges:
            header.setText(
                i18n.text(
                    "A · {0} · {1} · Only t0 must be within the range of each flight. The context may exceed it."
                ).format(f"{title(session)}", f"{AXIS_NAMES[axis]}")
            )
            self.origins = QComboBox()
            self.origins.currentIndexChanged.connect(self.choose_origin)
            layout.addWidget(self.origins)
        else:
            header.setText(
                (
                    i18n.text(
                        "Source stop · {0} · {1} s · {2} · {3} °/s · {4} ms"
                    ).format(
                        f"{title(session)}",
                        f"{(event.at_us - session['first_us']) / 1000000.0:.3f}",
                        f"{AXIS_NAMES[event.axis]}",
                        f"{event.direction * event.amplitude:+.0f}",
                        f"{event.duration_ms:.3f}",
                    )
                )
                + (i18n.text(" · capped peak") if event.plateau else "")
            )
        self.sessions = QListWidget()
        self.sessions.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.sessions.setMaximumHeight(108)
        seen = {source(session)}
        for other in sessions:
            if (
                not other.get("frames")
                or not other.get("sha256")
                or source(other) in seen
            ):
                continue
            seen.add(source(other))
            self.others.append(other)
            self.sessions.addItem(QListWidgetItem(title(other)))
        self.sessions.setVisible(bool(self.others))
        if ranges:
            self.sessions.selectAll()
        self.sessions.itemSelectionChanged.connect(self.scope_changed)
        if self.others:
            hint = label()
            hint.setText(
                i18n.text(
                    "Search other checked flights. Deselect a session to remove it."
                )
                if ranges
                else i18n.text(
                    "The search starts in this flight. Select the other sessions to include, even if the name of the machine differs."
                )
            )
            layout.addWidget(hint)
        layout.addWidget(self.sessions)
        row = QHBoxLayout()
        self.confirm = QCheckBox(
            i18n.text("I confirm the same machine for the selected sessions")
        )
        self.confirm.setVisible(bool(self.others))
        self.confirm.setEnabled(False)
        self.strict = QCheckBox(i18n.text("Strict mode"))
        self.rejected = QCheckBox(i18n.text("See refusals"))
        for box in (self.confirm, self.strict, self.rejected):
            row.addWidget(box)
            box.toggled.connect(self.refresh)
        layout.addLayout(row)
        self.status = label()
        layout.addWidget(self.status)
        self.grid = table(
            [
                i18n.text("Rank"),
                i18n.text("Distance"),
                i18n.text("Session"),
                i18n.text("Relative t0 (s)"),
                i18n.text("Axis"),
                i18n.text("Peak (°/s)"),
                i18n.text("Peak deviation", context="witnesses"),
                i18n.text("Duration difference"),
                i18n.text("Throttle gap"),
                i18n.text("Decision"),
            ]
        )
        self.grid.currentCellChanged.connect(self.select)
        layout.addWidget(self.grid, 1)
        self.detail = label()
        layout.addWidget(self.detail)
        row = QHBoxLayout()
        self.open_button = QPushButton(i18n.text("Open in Curves"))
        self.open_button.clicked.connect(self.open_stop)
        self.explain = QPushButton(i18n.text("Details of the ranking..."))
        self.explain.clicked.connect(self.show_distance)
        row.addWidget(self.explain)
        self.exclude = QPushButton(i18n.text("Spread Pair"))
        self.exclude.clicked.connect(self.toggle_pair)
        row.addWidget(self.exclude)
        self.compare_button = QPushButton(i18n.text("Compare A/B..."))
        self.compare_button.clicked.connect(self.compare_selected)
        row.addWidget(self.compare_button)
        self.settings = QPushButton(i18n.text("Differences in settings..."))
        self.settings.clicked.connect(self.show_settings)
        close = QPushButton(i18n.text("Close"))
        close.clicked.connect(self.reject)
        row.addWidget(self.settings)
        row.addStretch()
        row.addWidget(self.open_button)
        row.addWidget(close)
        layout.addLayout(row)
        self.errors = []
        self.scope_changed()

    def selected_sessions(self):
        return [
            self.session,
            *(
                s
                for i, s in enumerate(self.others)
                if self.sessions.item(i).isSelected()
            ),
        ]

    def scope_changed(self):
        self.confirm.setChecked(False)
        selected = self.selected_sessions()
        self.confirm.setEnabled(len(selected) > 1)
        missing = [s for s in selected if source(s) not in self.pools]
        if missing and not self.worker:
            self.sessions.setEnabled(False)
            self.worker = LoadWorker(self.cache, missing)
            self.worker.loaded.connect(self.received)
            self.worker.finished.connect(self.complete)
            self.worker.start()
        self.refresh()

    def choose_origin(self):
        self.event = self.origins.currentData()
        self.refresh()

    def received(self, pool):
        key = source(pool.session)
        if self.ranges and not pool.reason:
            pick = self.ranges[key]
            stops = tuple(
                s
                for s in pool.stops
                if s.identity.axis == self.axis
                and pick.start_us
                <= s.identity.at_us - pool.session["first_us"]
                < pick.stop_us
            )
            pool = replace(pool, stops=stops, reason="" if stops else "outside")
            if key == source(self.session):
                for s in stops:
                    t = (s.identity.at_us - self.session["first_us"]) / 1e6
                    self.origins.addItem(
                        (
                            i18n.text("Stop A · {0} s · {1} °/s · {2} ms").format(
                                f"{t:.6f}",
                                f"{s.identity.direction * s.peak:+.0f}",
                                f"{s.duration_ms:.2f}",
                            )
                        )
                        + (i18n.text(" · capped peak") if s.plateau else "")
                        + (i18n.text(" · excluded") if s.blocked else ""),
                        s,
                    )
        self.pools[key] = pool

    def complete(self):
        self.errors = self.worker.errors
        self.worker.deleteLater()
        self.worker = None
        self.sessions.setEnabled(True)
        self.refresh()

    def done(self, result):
        if self.worker:
            self.worker.requestInterruption()
            self.worker.wait()
        super().done(result)

    def refresh(self):
        self.grid.setRowCount(0)
        self.rows = []
        self.select(-1)
        if self.worker:
            self.status.setText(i18n.text("Reading setpoint and throttle..."))
            return
        pools = [
            self.pools[source(s)]
            for s in self.selected_sessions()
            if source(s) in self.pools
        ]
        notes = [
            *self.errors,
            *(f"{p.session['file']} · {REASONS[p.reason]}" for p in pools if p.reason),
        ]
        if self.ranges:
            origin = self.event
            pools = [p for p in pools if source(p.session) != source(self.session)]
        else:
            origin = next(
                (
                    e
                    for p in pools
                    if source(p.session) == source(self.session)
                    for e in p.stops
                    if e.identity.axis == self.event.axis
                    and e.identity.anchor == self.event.anchor
                ),
                None,
            )
        if origin is None:
            self.status.setText(
                i18n.text("Source stop unavailable. ") + " · ".join(notes)
            )
            return
        if origin.gas_mean is not None:
            notes.insert(
                0,
                (
                    i18n.text("Source · throttle {0} · average on 150 ms {1} %").format(
                        f"{REGIMES[origin.gas_state]}", f"{origin.gas_mean:.2f}"
                    )
                ),
            )
        else:
            notes.insert(
                0,
                i18n.text("Source · unknown or incomplete historical throttle"),
            )
        try:
            flights = live_flights(self.cache, self.selected_sessions())
        except (sqlite3.Error, OSError, ValueError) as exc:
            self.status.setText(
                i18n.text("Profiles not available · {0}").format(f"{exc}")
            )
            return
        uid = flights[0].uid
        ambiguous = not uid and len({f.uid for f in flights if f.uid}) > 1
        confirmed = set()
        unknown = False
        for f in flights[1:]:
            if (uid and f.uid and uid != f.uid) or (ambiguous and f.uid):
                notes.append(
                    i18n.text("{0} · separate profiles, check associations").format(
                        f"{f.log['file']}"
                    )
                )
            elif uid and uid == f.uid:
                confirmed.add(f.key)
            else:
                unknown = True
                if self.confirm.isChecked():
                    confirmed.add(f.key)
        self.confirm.setEnabled(unknown)
        if uid:
            notes.append(
                i18n.text("Source profile · {0} · ID recognition").format(f"{uid[:8]}")
            )
        if self.ranges and origin.blocked:
            notes.append(i18n.text("Excluded source stop"))
        self.origin = origin
        try:
            excluded = pair_exclusions(self.cache, origin)
        except (sqlite3.Error, OSError) as exc:
            self.status.setText(
                i18n.text("Exclusions not available · {0}").format(f"{exc}")
            )
            return
        self.ranking = rank(
            origin,
            pools,
            strict=self.strict.isChecked(),
            confirmed=confirmed,
            excluded=excluded,
        )
        counts = Counter(k for c in self.ranking.refused for k in c.refusals)
        valid = len(self.ranking.matches)
        total = valid + len(self.ranking.refused)
        self.rows = (
            list(self.ranking.refused)
            if self.rejected.isChecked()
            else [m.comparison for m in self.ranking.visible]
        )
        limits = [n / 2 if self.strict.isChecked() else n for n in LIMITS]
        mode = (
            i18n.text("Refusal per session")
            if self.rejected.isChecked()
            else (
                i18n.text("Increasing distance · lines displayed {0}").format(
                    f"{len(self.rows)}"
                )
            )
        )
        text = i18n.text(
            "{0} / {1} eligible · {2} · thresholds {3} %, {4} ms, {5} points"
        ).format(
            f"{valid}",
            f"{total}",
            f"{mode}",
            f"{limits[0]:g}",
            f"{limits[1]:g}",
            f"{limits[2]:g}",
        )
        if not valid:
            text = i18n.text("No eligible reference · ") + text
        if counts:
            notes.append(" · ".join(f"{REASONS[k]} ({n})" for k, n in counts.items()))
        self.status.setText("\n".join([text, *notes]))
        lines = []
        for i, c in enumerate(self.rows):
            b = c.candidate
            s = self.pools[b.source].session
            verdict = (
                i18n.text("Refusal")
                if not c.eligible
                else i18n.text("To be checked")
                if origin.plateau or b.plateau
                else i18n.text("Candidate")
            )
            lines.append(
                [
                    str(i + 1) if c.eligible else "—",
                    f"{self.ranking.visible[i].distance:.5f}" if c.eligible else "—",
                    f"{s['file']} · {s['index']}",
                    f"{(b.identity.at_us - s['first_us']) / 1e6:.3f}",
                    AXIS_NAMES[b.identity.axis],
                    f"{b.identity.direction * b.peak:+.1f}",
                    f"{c.peak_pct:.2f} %",
                    f"{c.duration_ms:.3f} ms",
                    "?" if c.gas_points is None else f"{c.gas_points:.2f} pts",
                    verdict,
                ]
            )
        fill(self.grid, lines)
        if lines:
            self.grid.selectRow(0)

    def select(self, row, *_):
        self.detail.clear()
        self.compare_button.setEnabled(
            row >= 0 and not HARD_REFUSALS.intersection(self.rows[row].refusals)
        )
        self.exclude.setEnabled(
            row >= 0
            and (self.rows[row].eligible or "pair_excluded" in self.rows[row].refusals)
        )
        self.explain.setEnabled(row >= 0 and self.rows[row].eligible)
        self.open_button.setEnabled(row >= 0)
        self.settings.setEnabled(
            row >= 0 and self.rows[row].candidate.source != source(self.session)
        )
        if row < 0:
            return
        c = self.rows[row]
        self.exclude.setText(
            i18n.text("Reintegrate pair")
            if "pair_excluded" in c.refusals
            else i18n.text("Spread Pair")
        )
        self.compare_button.setText(
            i18n.text("Compare A/B...")
            if c.eligible
            else i18n.text("Compare manually...")
        )
        b = c.candidate
        s = self.pools[b.source].session
        gas = "?" if b.gas_mean is None else f"{b.gas_mean:.2f} %"
        lines = [
            title(s),
            (
                i18n.text(
                    "Return {0} ms · throttle {1} · mean {2} · PID profile not confirmed"
                ).format(f"{b.duration_ms:.3f}", f"{REGIMES[b.gas_state]}", f"{gas}")
            ),
        ]
        if self.event.plateau or b.plateau:
            lines.append(i18n.text("Capped peak · return time is ambiguous."))
        if c.eligible:
            parts = self.ranking.visible[row].components
            context = []
            for p in parts[-2:]:
                a_value = getattr(self.origin.inputs, p.key)
                b_value = getattr(b.inputs, p.key)
                unknown = (
                    i18n.text("unknown", context="cell_voltage")
                    if p.key == "cell_v"
                    else i18n.text("unknown")
                )
                value = " → ".join(
                    f"{v:.2f} {p.unit}" if v is not None else unknown
                    for v in (a_value, b_value)
                )
                if a_value is None and b_value is None:
                    value = unknown
                context.append(
                    f"{CRITERIA[p.key]} {value}"
                    + (i18n.text(" (excluded)") if not p.used else "")
                )
            lines.append(" · ".join(context))
        if c.refusals:
            lines.append(" · ".join(REASONS[k] for k in c.refusals))
        self.detail.setText("\n".join(lines))

    def compare_selected(self):
        c = self.rows[self.grid.currentRow()]
        if HARD_REFUSALS.intersection(c.refusals):
            return
        sides = (
            (self.session, self.origin),
            (self.pools[c.candidate.source].session, c.candidate),
        )
        d = PairDialog(
            self, self.cache, sides, c.refusals, tuple(REASONS[k] for k in c.refusals)
        )
        d.exec()
        d.deleteLater()

    def toggle_pair(self):
        c = self.rows[self.grid.currentRow()]
        try:
            exclude_pair(self.cache, self.origin, c.candidate, c.eligible)
        except (sqlite3.Error, OSError, ValueError) as exc:
            self.status.setText(i18n.text("Unable to register · {0}").format(f"{exc}"))
            return
        self.pairs_changed.emit()
        self.refresh()

    def show_distance(self):
        d = DistanceDialog(
            self, self.origin, self.ranking.visible[self.grid.currentRow()]
        )
        d.exec()
        d.deleteLater()

    def show_settings(self):
        b = self.rows[self.grid.currentRow()].candidate
        if b.source == source(self.session):
            self.status.setText(i18n.text("Same session · Saved settings are common."))
            return
        try:
            flights = live_flights(
                self.cache, [self.session, self.pools[b.source].session]
            )
        except (sqlite3.Error, OSError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        d = ConfigurationDialog(self, flights, flights[0])
        d.exec()
        d.deleteLater()

    def open_stop(self):
        b = self.rows[self.grid.currentRow()].candidate
        self.target = (self.pools[b.source].session, b)
        self.accept()
