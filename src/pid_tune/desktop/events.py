"""Browse input events without changing the PID tracking selection."""

import sqlite3

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..analysis.events import analyze_session
from ..analysis.navigation import Selection
from ..blackbox.settings import AXES
from ..storage.annotations import Identity, Review, history, save, unmatched
from .annotations import STATES as DECISIONS
from .annotations import ReviewDialog, summary
from .layout import ActionRow
from .maneuvers import number, table
from .response import label
from .stop_response import ResponseDialog, status
from .timeline import Overview
from .witnesses import WitnessDialog

KINDS = {
    "stop": i18n.text("Stop"),
    "reverse": i18n.text("Inversion"),
    "throttle": i18n.text("Change in throttle"),
}
NAMES = {
    "roll": i18n.text("Roll"),
    "pitch": i18n.text("Pitch"),
    "yaw": i18n.text("Yaw"),
    "gas": i18n.text("Throttle"),
}
STATES = {
    "low": i18n.text("Low throttle"),
    "held": i18n.text("Steady"),
    "variable": i18n.text("Variables"),
    "unknown": i18n.text("Unknown", context="events"),
    "recovery": i18n.text("Recovery"),
}
MESSAGES = {
    "missing": i18n.text("Unavailable records and throttle or unknown units."),
    "clock": i18n.text("Invalid clock · inspect frames in Curves."),
    "excluded": i18n.text("No usable free Acro segment."),
    "empty": i18n.text(
        "No movement meets the profile thresholds. The curves are still available."
    ),
}


class EventStrip(Overview):
    """Markers share the frame scale and drag selection of the session strip."""

    picked = Signal(int)

    def __init__(self):
        super().__init__(compact=True)
        self.setFixedHeight(86)
        self.rows = []
        self.current = -1
        self.setToolTip(
            i18n.text(
                "Acro in turquoise, CHIRP in purple, exclusions in grey. Click on a marker to select the maneuver. Slide to open a range."
            )
        )

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.session:
            return
        p = QPainter(self)
        width = self.width()
        for lane, name in enumerate(KINDS.values()):
            y = 34 + lane * 17
            p.fillRect(0, y, width, 16, QColor("#121d30"))
            p.setPen(QColor("#a4b2c6"))
            p.drawText(3, y + 13, name)
        for i, e in enumerate(self.rows):
            x = int(width * e.anchor / self.session["frames"])
            y = 34 + tuple(KINDS).index(e.kind) * 17
            color = "#5de0cb" if e.direction > 0 else "#ffba62"
            if i == self.current:
                p.fillRect(x - 3, y, 7, 16, QColor("#ffffff"))
            p.fillRect(x - 1, y + 2, 3, 12, QColor(color))
        p.end()

    def mouseReleaseEvent(self, event):
        x = round(event.position().x())
        lane = int((event.position().y() - 34) // 17)
        if self.drag is not None and abs(self.drag - x) <= 3 and 0 <= lane < len(KINDS):
            self.drag = None
            candidates = [
                (abs(e.anchor * self.width() / self.session["frames"] - x), i)
                for i, e in enumerate(self.rows)
                if e.kind == tuple(KINDS)[lane]
            ]
            if candidates:
                distance, row = min(candidates)
                if distance <= 9:
                    self.picked.emit(row)
            return
        super().mouseReleaseEvent(event)


class EventWorker(QThread):
    def __init__(self, explorer, analyze=analyze_session):
        super().__init__()
        self.analyze = analyze
        self.cache = explorer.cache
        self.session = explorer.session
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = self.analyze(
                self.cache, self.session, self.isInterruptionRequested
            )
        except InterruptedError:
            self.error = i18n.text("Detection canceled")
        except (ValueError, OSError, KeyError, sqlite3.Error) as exc:
            self.error = str(exc)


def show_witnesses(panel, event):
    session = panel.explorer.session
    dialog = WitnessDialog(
        panel,
        panel.explorer.cache,
        session,
        event,
        panel.sessions,
    )
    dialog.pairs_changed.connect(panel.pairs_changed)
    if dialog.exec() and dialog.target and session is panel.explorer.session:
        navigate_stop(panel, *dialog.target)
    dialog.deleteLater()


def navigate_stop(panel, target, stop):
    session = panel.explorer.session
    if target is not session:
        panel.select_session.emit(target)
    if target is panel.explorer.session:
        panel.open_explorer.emit()
        data = panel.explorer.plot.traces
        if data is not None:
            i = AXES.index(stop.identity.axis)
            a, b = stop.view
            ref = Selection(
                int(data.x[a]),
                int(data.x[b - 1]) + 1,
                (stop.identity.anchor,),
                i,
                i18n.text("Reference"),
                (f"setpoint[{i}]", f"gyroADC[{i}]", "setpoint[3]"),
            )
            panel.explorer.restore(ref.encode(data))


class EventsPanel(QWidget):
    pairs_changed = Signal()
    reviewed = Signal()
    select_session = Signal(object)
    finished = Signal()
    open_explorer = Signal()

    def __init__(self, explorer):
        super().__init__()
        self.sessions = []
        self.explorer = explorer
        self.worker = None
        self.result = None
        self.rows = []
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        self.status = label()
        self.status.setObjectName("eyebrow")
        header.addWidget(self.status, 1)
        self.scan = QPushButton(i18n.text("Detect maneuvers"))
        self.scan.clicked.connect(self.start)
        self.orphan_button = QPushButton()
        self.orphan_button.clicked.connect(self.show_unmatched)
        header.addWidget(self.orphan_button)
        header.addWidget(self.scan)
        layout.addLayout(header)
        self.strip = EventStrip()
        self.strip.picked.connect(lambda row: self.grid.setCurrentCell(row, 0))
        self.strip.selected.connect(self.open_range)
        layout.addWidget(self.strip)

        def combo(title, items):
            box = QComboBox()
            box.addItem(title, None)
            for key, name in items.items():
                box.addItem(name, key)
            return box

        self.kind = combo(i18n.text("All maneuvers"), KINDS)
        self.axis = combo(i18n.text("All axes", context="events"), NAMES)
        self.direction = combo(
            i18n.text("Both directions"),
            {1: i18n.text("Positive"), -1: i18n.text("Negative")},
        )
        self.gas = combo(i18n.text("All throttle levels"), STATES)
        self.measurement = combo(
            i18n.text("Measurements"),
            {
                "complete": i18n.text("Full stops"),
                "partial": i18n.text("Partial stops"),
                "rebound": i18n.text("Reverse excursion ≥ 10 ms"),
                "contact": i18n.text("Motor limit", context="events"),
            },
        )
        self.review_filter = combo(
            i18n.text("Annotations"),
            {
                "active": i18n.text("Eligible"),
                "annotated": i18n.text("Annotated"),
                "none": i18n.text("No annotation"),
                **{k: v for k, v in DECISIONS.items() if k},
            },
        )
        self.order = combo(
            i18n.text("Timeline"),
            {
                "peak": i18n.text("Amplitude ↓"),
                "duration": i18n.text("Duration", context="events"),
            },
        )
        self.filters = (
            self.kind,
            self.axis,
            self.direction,
            self.gas,
            self.order,
            self.measurement,
            self.review_filter,
        )
        for box in self.filters:
            box.currentIndexChanged.connect(self.refresh)
        reset = QPushButton(i18n.text("Reset"))
        reset.clicked.connect(self.reset)
        layout.addWidget(
            ActionRow(
                (self.kind, self.axis, self.direction, self.gas),
                (self.measurement, self.review_filter, self.order, reset),
            )
        )
        self.grid = table(
            [
                i18n.text("Passage"),
                i18n.text("Relative t0 (s)"),
                i18n.text("Maneuver"),
                i18n.text("Axis"),
                i18n.text("Direction"),
                i18n.text("Amplitude"),
                i18n.text("Duration (ms)"),
                i18n.text("Throttle"),
                i18n.text("Response"),
                i18n.text("Annotation"),
            ]
        )
        self.grid.currentCellChanged.connect(self.select)
        self.grid.cellDoubleClicked.connect(self.open_event)
        layout.addWidget(self.grid, 1)
        self.detail = label()
        layout.addWidget(self.detail)
        self.previous = QPushButton(i18n.text("‹ Previous"))
        self.next = QPushButton(i18n.text("Next ›"))
        self.previous.clicked.connect(lambda: self.move(-1))
        self.next.clicked.connect(lambda: self.move(1))
        self.jump = QPushButton(i18n.text("Open in Curves"))
        self.jump.clicked.connect(self.open_event)
        self.similar = QPushButton(i18n.text("Find a similar maneuver…"))
        self.similar.clicked.connect(self.find_similar)
        self.edit = QPushButton(i18n.text("Annotate…"))
        self.edit.clicked.connect(self.annotate)
        self.inspect = QPushButton(i18n.text("Measures..."))
        self.inspect.clicked.connect(self.inspect_event)
        layout.addWidget(
            ActionRow(
                (self.previous, self.next, self.similar),
                (self.edit, self.inspect, self.jump),
            )
        )
        self.bind()

    def bind(self):
        if self.worker:
            self.worker.requestInterruption()
        self.result = None
        self.records = {}
        self.orphans = {}
        self.blocked = set()
        self.failure = ""
        self.strip.session = self.explorer.session
        self.strip.selection = None
        self.strip.update()
        self.reset()

    def reset(self):
        for box in self.filters:
            box.blockSignals(True)
            box.setCurrentIndex(0)
            box.blockSignals(False)
        self.refresh()

    def start(self):
        if self.worker or not self.explorer.session:
            return
        self.scan.setEnabled(False)
        self.worker = EventWorker(self.explorer)
        self.worker.finished.connect(self.complete)
        self.worker.start()
        self.status.setText(i18n.text("Searching entire session…"))

    def complete(self):
        job = self.worker
        self.worker = None
        self.scan.setEnabled(True)
        if job.session is self.explorer.session:
            self.result = job.result
            self.reload_reviews()
            if job.error:
                self.status.setText(job.error)
        job.deleteLater()
        self.finished.emit()

    def identity(self, event):
        return Identity.of(self.result.method, event)

    def review(self, event):
        return self.records.get(self.identity(event), (Review(),))[0]

    def reload_reviews(self):
        self.failure = ""
        try:
            self.records = history(self.explorer.cache, self.explorer.session)
        except (sqlite3.Error, OSError) as exc:
            self.records = {}
            self.failure = i18n.text("Annotations unavailable · {0}").format(f"{exc}")
        keys = {self.identity(e) for e in self.result.events} if self.result else set()
        self.orphans = unmatched(self.records, keys)
        blocked = {k for k, v in self.records.items() if k in keys and v[0].blocked}
        changed = blocked != self.blocked
        self.blocked = blocked
        self.refresh()
        if changed or self.failure:
            self.reviewed.emit()

    def show_unmatched(self):
        dialog = QDialog(self)
        dialog.setWindowTitle(i18n.text("Annotations without a matching maneuver"))
        dialog.resize(720, 380)
        layout = QVBoxLayout(dialog)
        help_text = label()
        help_text.setText(
            i18n.text(
                "To take a note, select the new maneuver in Events, then choose the revision to associate in Annoter."
            )
        )
        layout.addWidget(help_text)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(
            "\n\n".join(
                (
                    i18n.text("{0} · {1} {2} · {3} s · frame {4}\n{5}").format(
                        f"{key.method}",
                        f"{key.kind}",
                        f"{key.axis}",
                        f"{key.at_us / 1000000.0:.6f}",
                        f"{key.anchor}",
                        f"{summary(r)}",
                    )
                )
                for key, r in self.orphans.items()
            )
        )
        layout.addWidget(text)
        dialog.exec()
        dialog.deleteLater()

    def annotate(self):
        row = self.grid.currentRow()
        if row < 0:
            return
        session = self.explorer.session
        e = self.rows[row]
        key = self.identity(e)
        versions = self.records.get(key, [])
        dialog = ReviewDialog(
            self,
            f"{KINDS[e.kind]} · {NAMES[e.axis]} · {e.at_us / 1e6:.6f} s",
            versions,
            self.orphans,
        )
        if dialog.exec() and session is self.explorer.session:
            error = ""
            try:
                save(
                    self.explorer.cache,
                    session,
                    key,
                    versions[0].revision if versions else 0,
                    dialog.value(),
                )
            except (ValueError, sqlite3.Error, OSError) as exc:
                error = str(exc)
            self.reload_reviews()
            for i, current in enumerate(self.rows):
                if self.identity(current) == key:
                    self.grid.setCurrentCell(i, 0)
                    break
            if error:
                self.status.setText(error)
        dialog.deleteLater()

    def refresh(self):
        self.grid.setRowCount(0)
        self.rows = []
        self.strip.rows = self.rows
        self.select(-1)
        self.orphan_button.setVisible(bool(self.orphans))
        self.orphan_button.setText(
            i18n.text("To be re-associated ({0})…").format(f"{len(self.orphans)}")
        )
        result = self.result
        if result is None:
            self.status.setText(
                i18n.text(
                    "Full session · Free Acro outside CHIRP · detection on setpoint"
                )
            )
            return
        gas = self.gas.currentData()
        wanted = self.review_filter.currentData()
        for e in result.events:
            if any(
                box.currentData() not in (None, value)
                for box, value in zip(
                    self.filters[:3], (e.kind, e.axis, e.direction), strict=True
                )
            ):
                continue
            if (
                gas
                and gas != (e.gas.state if e.gas else "unknown")
                and not (gas == "recovery" and e.gas and e.gas.recovery)
            ):
                continue
            mode = self.measurement.currentData()
            r = e.response
            if mode and (
                not r
                or not {
                    "complete": r.complete,
                    "partial": not r.complete,
                    "rebound": r.inverse_held,
                    "contact": bool(r.contacts),
                }[mode]
            ):
                continue
            rview = self.review(e)
            if wanted and not {
                "active": not rview.blocked,
                "annotated": rview.active,
                "none": not rview.active,
            }.get(wanted, rview.decision == wanted):
                continue
            self.rows.append(e)
        if self.order.currentIndex() == 1:
            self.rows.sort(key=lambda e: (e.axis == "gas", -e.amplitude))
        elif self.order.currentIndex() == 2:
            self.rows.sort(key=lambda e: -e.duration_ms)
        passages = len({e.passage for e in self.rows})
        message = MESSAGES.get(
            result.status,
            (
                i18n.text("{0} / {1} events · {2} segments · Free Acro").format(
                    f"{len(self.rows)}", f"{len(result.events)}", f"{passages}"
                )
            ),
        )
        if result.missing:
            message += i18n.text(" · unavailable ") + " / ".join(
                NAMES[k] for k in result.missing
            )
        excluded = sum(self.review(e).decision == "excluded" for e in self.rows)
        wrong = sum(self.review(e).decision == "wrong" for e in self.rows)
        complete = sum(
            bool(e.response and e.response.complete)
            for e in self.rows
            if not self.review(e).blocked
        )
        if self.rows:
            message += i18n.text(
                " · {0} of which {1} complete stops · {2} excluded · {3} misclassified"
            ).format(
                f"{len(self.rows) - excluded - wrong}",
                f"{complete}",
                f"{excluded}",
                f"{wrong}",
            )
        self.status.setText(self.failure or message)
        self.grid.setRowCount(len(self.rows))
        for i, e in enumerate(self.rows):
            state = STATES[e.gas.state if e.gas else "unknown"]
            if e.gas and e.gas.recovery:
                state += i18n.text(" + throttle rise")
            fields = (
                str(e.passage),
                f"{(e.at_us - self.explorer.session['first_us']) / 1e6:.4f}",
                KINDS[e.kind],
                NAMES[e.axis],
                "+" if e.direction > 0 else "−",
                f"{e.amplitude:.1f} " + ("pts" if e.axis == "gas" else "°/s"),
                number(e.duration_ms),
                state,
                status(e),
                DECISIONS[self.review(e).decision]
                if self.review(e).decision
                else i18n.text("Note")
                if self.review(e).note
                else "—",
            )
            for j, text in enumerate(fields):
                cell = QTableWidgetItem(text)
                cell.setToolTip(text)
                self.grid.setItem(i, j, cell)
        if self.rows:
            self.grid.setCurrentCell(0, 0)

    def select(self, row, *_):
        valid = 0 <= row < len(self.rows)
        self.edit.setEnabled(
            valid and not self.failure and bool(self.explorer.session.get("sha256"))
        )
        self.similar.setEnabled(
            valid
            and self.rows[row].kind == "stop"
            and not self.review(self.rows[row]).blocked
            and not self.failure
            and bool(self.explorer.session.get("sha256"))
        )
        self.previous.setEnabled(valid and row > 0)
        self.next.setEnabled(valid and row + 1 < len(self.rows))
        self.jump.setEnabled(valid)
        self.inspect.setEnabled(
            valid and bool(self.rows[row].response or self.rows[row].bands)
        )
        self.strip.current = row if valid else -1
        self.strip.selection = self.rows[row].view if valid else None
        self.strip.update()
        self.detail.clear()
        if not valid:
            return
        e = self.rows[row]
        relative = (e.at_us - self.explorer.session["first_us"]) / 1e6
        extra = [
            (
                i18n.text(
                    "t₀ · frame {0} · {1} s from the beginning · native time {2} µs"
                ).format(f"{e.anchor}", f"{relative:.6f}", f"{e.at_us}")
            )
        ]
        if e.kind == "stop":
            extra.append(
                i18n.text("Peak → neutral")
                + (" · plateau ≥ 10 ms" if e.plateau else "")
            )
        elif e.kind == "reverse":
            extra.append(
                i18n.text("Opposite threshold {0} °/s · gyro offset {1} ms").format(
                    f"{number(-e.direction * e.opposite)}", f"{number(e.gyro_delay_ms)}"
                )
            )
        else:
            extra.append(
                i18n.text("Change {0} points · frames {1}–{2}").format(
                    f"{e.direction * e.amplitude:+.1f}", f"{e.first}", f"{e.stop - 1}"
                )
            )
        if e.gas:
            extra.append(
                i18n.text("Min. throttle {0} % · mean before {1} %").format(
                    f"{number(e.gas.minimum)}", f"{number(e.gas.before)}"
                )
            )
        if e.partial:
            extra.append(i18n.text("Partial context"))
        others = [
            NAMES[q.axis]
            for q in self.result.events
            if q.passage == e.passage and q is not e
        ]
        if others:
            extra.append(i18n.text("Simultaneous with ") + " / ".join(others))
        review = self.review(e)
        if review.active:
            extra.append(summary(review).replace("\n", " ")[:160])
        self.detail.setText(" · ".join(extra))

    def move(self, step):
        self.grid.setCurrentCell(self.grid.currentRow() + step, 0)

    def open_range(self, first, stop):
        self.open_explorer.emit()
        self.explorer.show_frames(first, stop)

    def find_similar(self):
        show_witnesses(self, self.rows[self.grid.currentRow()])

    def inspect_event(self):
        event = self.rows[self.grid.currentRow()]
        dialog = ResponseDialog(self, event, NAMES)
        if (
            dialog.exec()
            and self.grid.currentRow() >= 0
            and self.rows[self.grid.currentRow()] is event
        ):
            motor = dialog.motor.currentData() if event.response else None
            self.open_event(motor=motor)
        dialog.deleteLater()

    def open_event(self, *_, motor=None):
        row = self.grid.currentRow()
        if row < 0:
            return
        e = self.rows[row]
        self.open_explorer.emit()
        data = self.explorer.plot.traces
        if data is None:
            return
        i = AXES.index(e.axis) if e.axis in AXES else 0
        names = [
            f"setpoint[{i}]",
            f"gyroADC[{i}]",
            f"error[{i}]",
            "setpoint[3]",
            "motorMargin",
        ]
        if e.axis == "gas":
            names = [
                "setpoint[3]",
                "motorMargin",
                *(
                    f"{field}[{n}]"
                    for n in range(3)
                    for field in ("setpoint", "gyroADC")
                ),
            ]
        pins = (e.anchor,)
        if motor:
            names.append(motor)
        if e.response and e.response.command is not None:
            command_frame = int(
                data.time.searchsorted(e.at_us + round(e.response.duration_ms * 1000))
            )
            pins = (e.anchor, command_frame)
        a, b = e.view
        ref = Selection(
            int(data.x[a]),
            int(data.x[b - 1]) + 1,
            pins,
            i,
            i18n.text("Event"),
            tuple(names),
        )
        self.explorer.restore(ref.encode(data))
