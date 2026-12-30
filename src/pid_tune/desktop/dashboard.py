"""Progressive session dashboard. Only the current generation can publish results."""

import sqlite3

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..advisor import inspect_session
from ..advisor.plan import identity
from ..analysis.dashboard import BANDS, summarize
from ..analysis.health import visible_checks
from ..analysis.navigation import Selection
from ..analysis.witnesses import Pool
from ..blackbox.settings import AXES
from ..storage.profiles import live_flights
from .advisor import RULE_NAMES
from .advisor import reason as advisor_reason
from .diagnostics import RULES
from .health import HealthView
from .maneuvers import table
from .response import reason

ROWS = (
    i18n.text("Tracking RMS · °/s"),
    i18n.text("Gyro RMS · °/s"),
    i18n.text("Full stops"),
    i18n.text("Diagnostics", context="expert"),
    i18n.text("Tuning Advisor"),
    i18n.text("P / I / D settings"),
)


class SummaryThread(QThread):
    stage = Signal(int, str, object)

    def __init__(self, cache, session, generation):
        super().__init__()
        self.cache = cache
        self.session = session
        self.generation = generation
        self.error = ""

    def publish(self, key, result):
        if self.isInterruptionRequested():
            raise InterruptedError
        self.stage.emit(self.generation, key, summarize(key, result))

    def run(self):
        try:
            result = inspect_session(
                self.cache,
                self.session,
                self.isInterruptionRequested,
                publish=self.publish,
            )
            self.publish("advisor", result)
        except InterruptedError:
            pass
        except (ValueError, KeyError, OSError, sqlite3.Error) as exc:
            self.error = str(exc)


class Dashboard(QWidget):
    finished = Signal()
    updated = Signal()

    def __init__(self, window):
        super().__init__()
        self.host = window
        self.generation = 0
        self.worker = None
        self.pending = False
        self.message = ""
        self.hardware = None
        self.context = ""
        self.results = {}
        self.actions = {}
        self.checks = {}
        self.by_id = {}
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.start)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.health = HealthView(self)
        self.expert = QWidget()
        outer.addWidget(self.health)
        outer.addWidget(self.expert)
        layout = QVBoxLayout(self.expert)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        self.band = QComboBox()
        self.band.setAccessibleName(i18n.text("Gyro band common to the three axes"))
        for low, high in BANDS:
            self.band.addItem(f"Gyro · {low}–{high} Hz")
        self.band.currentIndexChanged.connect(self.draw)
        row.addWidget(self.band)
        self.run = QPushButton(i18n.text("Analyze"))
        self.run.setMinimumWidth(127)
        self.run.clicked.connect(self.toggle)
        row.addWidget(self.run)
        self.grid = table(
            [
                i18n.text("Free Acro · session"),
                i18n.text("Roll"),
                i18n.text("Pitch"),
                i18n.text("Yaw"),
            ]
        )
        self.grid.setRowCount(len(ROWS))
        self.grid.verticalHeader().moveSection(5, 0)
        self.grid.verticalHeader().setDefaultSectionSize(28)
        self.grid.setAccessibleName(i18n.text("Dashboard · Enter to view evidence"))
        self.grid.setSelectionBehavior(self.grid.SelectionBehavior.SelectItems)
        self.grid.cellClicked.connect(self.open)
        self.grid.cellActivated.connect(self.open)
        layout.addWidget(self.grid, 1)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.info)
        window.events_panel.reviewed.connect(self.invalidate)
        window.events_panel.pairs_changed.connect(self.invalidate)
        window.diagnostics.pairs_changed.connect(self.invalidate)

    def showEvent(self, event):
        if self.pending:
            self.timer.start(250)
        elif self.results:
            self.draw()

    def hideEvent(self, event):
        if not self.host.guided:
            self.timer.stop()

    def schedule(self, delay=250):
        # Guided imports continue even if the pilot opens another page first.
        if self.pending and (self.host.guided or self.isVisible()):
            self.timer.start(delay)

    def cancel(self):
        self.generation += 1
        self.pending = False
        self.timer.stop()
        if self.worker:
            self.worker.requestInterruption()

    def angle_summary(self):
        session = self.host.explorer.session
        if not session or not (angle := session.get("angle_tracking")):
            return ""
        values = angle["rms_dps"]
        return i18n.text(
            "ANGLE · RMS tracking error (roll / pitch / yaw) {0} °/s. Tuning advice requires Acro."
        ).format(
            " / ".join(
                i18n.decimal(f"{values[k]:.1f}") if values[k] is not None else "—"
                for k in AXES
            )
        )

    def guidance(self):
        session = self.host.explorer.session
        if not session:
            return ""
        if not session["capabilities"]["clock_valid"]:
            return i18n.text(
                "The rate of the log is invalid. Choose another flight to evaluate the tracking."
            )
        if not session["free_flight_ranges"] and session.get("angle_tracking"):
            return self.angle_summary()
        if not session["free_flight_ranges"]:
            return i18n.text(
                "No passage in Free Acro mode outside CHIRP. Choose another flight to analyze the movements."
            )
        if self.pending:
            return i18n.text("The log is ready. The analysis will start automatically.")
        if self.worker and self.worker.generation == self.generation:
            return i18n.text(
                "Analysis in progress · Completed steps {0} / 4. You can switch pages."
            ).format(f"{len(self.results)}")
        if "advisor" not in self.results:
            return i18n.text(
                "Incomplete analysis. Re-launch the calculation with the button above the table."
            )
        if session["status"] == "partial":
            return i18n.text(
                "Analysis completed with reservations. Consult the log’s warnings before interpreting the measurements."
            )
        return i18n.text(
            "Analysis completed. Consult the diagnosis before considering a modification."
        )

    def invalidate(self):
        self.cancel()
        self.results.clear()
        self.actions.clear()
        self.grid.clearContents()
        self.info.clear()
        s = self.host.explorer.session
        if not s:
            self.status.clear()
            return
        self.profile()
        self.pending = bool(
            s["free_flight_ranges"] and s["capabilities"]["clock_valid"]
        )
        self.band.setEnabled(self.pending)
        self.run.setEnabled(self.pending)
        self.run.setText(i18n.text("Cancel"))
        self.message = (
            i18n.text("Pending analysis")
            if self.pending
            else i18n.text("Invalid clock")
            if not s["capabilities"]["clock_valid"]
            else i18n.text("No free Acro range")
        )
        if not self.pending:
            self.run.setText(i18n.text("Not available"))
        self.draw()
        self.schedule()

    def profile(self):
        self.hardware = None
        s = self.host.explorer.session
        try:
            f = live_flights(self.host.cache, [s])[0]
            self.hardware = f.snapshot if f.uid else None
            text = (
                f"{f.snapshot.name} · {f.uid[:8]}"
                if f.snapshot and f.uid
                else i18n.text("Unconfirmed profile")
            )
        except OSError, ValueError, sqlite3.Error:
            text = i18n.text("Library unavailable")
        state = (
            i18n.text("Partial decoding")
            if s.get("status") == "partial"
            else i18n.text("Decoding completed")
        )
        self.context = f"{i18n.text('Session')} {s['index']} · {text} · {state}"

    def toggle(self):
        if self.pending or (self.worker and self.worker.generation == self.generation):
            self.cancel()
            self.message = i18n.text("Analysis canceled")
            self.run.setText(i18n.text("Rerun"))
            self.draw()
        else:
            self.invalidate()
            self.start()

    def start(self):
        self.timer.stop()
        if not self.pending or self.worker:
            return
        self.pending = False
        self.message = i18n.text("Detection of maneuvers...")
        self.worker = SummaryThread(
            self.host.cache, self.host.explorer.session, self.generation
        )
        self.draw()
        self.worker.stage.connect(self.receive)
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def receive(self, generation, key, result):
        if generation != self.generation:
            return
        self.results[key] = result
        if key == "advisor" and "diagnostics" in self.results:
            panel = self.host.diagnostics
            if panel.result is self.results["diagnostics"][0] and result[1]:
                panel.pool = Pool(self.host.explorer.session, tuple(result[1].values()))
                panel.update_witness()
        self.message = {
            "events": i18n.text("Spectrum analysis..."),
            "diagnostics": i18n.text("Computing tracking…"),
            "tracking": i18n.text("Advisor checks…"),
            "advisor": i18n.text("Analysis completed"),
        }[key]
        self.draw()

    def complete(self):
        job = self.worker
        self.worker = None
        job.deleteLater()
        if job.generation == self.generation:
            if job.error:
                self.message = i18n.text("Analysis interrupted · ") + job.error
            self.run.setText(i18n.text("Refresh"))
            self.draw()
        else:
            self.schedule(50)
        self.finished.emit()

    def cell(self, row, col, text, tip="", action=None, warning=False):
        item = QTableWidgetItem(text)
        item.setToolTip(tip or text)
        if action:
            item.setForeground(QColor("#ffbe75" if warning else "#67dece"))
            self.actions[row, col] = action
        self.grid.setItem(row, col, item)

    def draw(self):
        s = self.host.explorer.session
        if not s:
            return
        self.status.setText(self.context + " · " + self.message)
        self.actions.clear()
        stages = self.results
        report = stages.get("advisor", ({},))[0]
        self.by_id = {identity(c): c for c in report.get("cards", ())}
        hidden = {
            k
            for k, c in self.by_id.items()
            if self.host.diagnostics.settings.value(
                f"{self.host.diagnostics.prefix}advisor/{c['revision']}/hidden",
                False,
                type=bool,
            )
        }
        self.checks = visible_checks(report, hidden)
        waiting = self.pending or (
            self.worker and self.worker.generation == self.generation
        )
        for row, name in enumerate(ROWS):
            self.cell(row, 0, name)
            for col in range(1, 4):
                self.cell(
                    row,
                    col,
                    i18n.text("Waiting...") if waiting else i18n.text("Not assessed"),
                    self.message,
                )
        h = self.host
        for i, axis in enumerate(AXES):
            col = i + 1
            param = axis + "PID"
            entry = s["parameters"].get(param, {})
            pid = entry.get("value")
            caps = s["capabilities"]["axes"][axis]
            signals = ", ".join(
                k
                for k, ok in (
                    (i18n.text("Gyro"), caps["gyro"]),
                    (i18n.text("Setpoint"), caps["setpoint"]),
                )
                if ok
            )
            tip = i18n.text("Header · {0} · {1} · recorded terms {2}").format(
                f"{param}",
                f"{signals}",
                f"{' '.join(caps['contributions']) or 'absents'}",
            )
            text = (
                " / ".join(str(pid.get(k, "—")) for k in "PID")
                if isinstance(pid, dict) and entry["state"] in ("present", "zero")
                else i18n.text("Not provided", context="dashboard")
            )
            self.cell(5, col, text, tip, ("settings", param))
            if s.get("angle_tracking") and not s["free_flight_ranges"]:
                rms = s["angle_tracking"]["rms_dps"][axis]
                if rms is not None:
                    self.cell(0, col, f"ANGLE · {rms:.2f}", self.guidance())
            if t := stages.get("tracking"):
                a = t.axes[i]
                m = a.metrics
                text = (
                    f"{m.rms:.2f} · {m.duration_us / 1e6:.1f} s"
                    if m
                    else i18n.text("Not available")
                )
                tip = (
                    (
                        i18n.text("{0} · P95 {1} °/s · {2} ranges").format(
                            f"{t.method}", f"{m.p95_abs:.2f}", f"{m.runs}"
                        )
                    )
                    if m
                    else " · ".join(map(reason, a.blockers))
                )
                self.cell(0, col, text, tip, ("tracking", i))
            if "events" in stages:
                timeline, counts, _ = stages["events"]
                e = counts[axis]
                text = (
                    (
                        i18n.text("{0} · {1} {2}").format(
                            f"{e.complete}",
                            f"{e.rebounds}",
                            i18n.counted(e.rebounds, "rebound", "rebounds"),
                        )
                    )
                    if e.complete
                    else i18n.text("Not measurable")
                    if e.total
                    else i18n.text("No stop")
                    if axis not in timeline.missing
                    else i18n.text("Missing setpoint")
                )
                tip = i18n.text(
                    "{0} · {1} eligible stops · {2} complete without bounce candidate"
                ).format(
                    f"{timeline.method}", f"{e.total}", f"{e.complete - e.rebounds}"
                )
                self.cell(2, col, text, tip, ("events", axis), bool(e.rebounds))
            if "diagnostics" in stages:
                report, bands = stages["diagnostics"]
                if measurement := bands[self.band.currentIndex()][axis]:
                    low, high, rms = measurement
                    spec = report.spectra[axis]
                    self.cell(
                        1,
                        col,
                        f"{rms:.2f} · {low}–{high} Hz",
                        (
                            i18n.text(
                                "{0} · Hann · {1} windows · average in power"
                            ).format(f"{spec.source}", f"{len(spec.windows.starts)}")
                        ),
                        ("noise", axis),
                    )
                else:
                    self.cell(
                        1,
                        col,
                        i18n.text("Not measurable"),
                        i18n.text("Band out of range or empty")
                        if axis in report.spectra
                        else report.coverage["mechanical", axis],
                        ("coverage", axis),
                    )
                cards = [
                    c
                    for c in report.cards
                    if c.axis == axis and not h.diagnostics.masked(c)
                ]
                self.cell(
                    3,
                    col,
                    f"{len(cards)} · {RULES[cards[0].rule]}"
                    if cards
                    else i18n.text("See cover"),
                    i18n.text("Visible findings · Free Acro · experimental thresholds")
                    if cards
                    else i18n.text(
                        "No visible findings · check the coverage of each check"
                    ),
                    ("diagnostics", axis) if cards else ("coverage", axis),
                    bool(cards),
                )
            if "advisor" in stages:
                report, _ = stages["advisor"]
                by_id = self.by_id
                visible = [k for k in self.checks if by_id[k]["scope"]["axis"] == axis]
                checks = report.get("plan", {}).get("checks", {})
                active = [k for k in visible if checks[k]["action"]]
                blocked = [k for k in visible if checks[k]["status"] == "blocked"]
                missing = [k for k in visible if checks[k]["status"] == "insufficient"]
                first = (
                    by_id[(active or blocked or missing or visible)[0]]
                    if visible
                    else None
                )
                text = (
                    RULE_NAMES[first["rule_id"]]
                    if active
                    else i18n.text("Prerequisite blockers")
                    if blocked
                    else i18n.text("Insufficient data")
                    if missing
                    else i18n.text("No deviation observed")
                    if visible
                    else i18n.text("All masked")
                )
                tip = i18n.text(
                    "{0} · {1} to be examined · {2} Blocked · {3} insufficient"
                ).format(
                    f"{report['profile']}",
                    f"{len(active)}",
                    f"{len(blocked)}",
                    f"{len(missing)}",
                )
                if first:
                    tip += "\n" + advisor_reason(first["reason"])
                self.cell(
                    4, col, text, tip, ("advisor", first), bool(active or blocked)
                )
        note = i18n.text("Click on a measure to see its source · Alt+← to return.")
        if "events" in stages:
            timeline, _, excluded = stages["events"]
            note = (
                i18n.text("{0} maneuvers · {1} excluded · ").format(
                    f"{len(timeline.events)}", f"{excluded}"
                )
            ) + note
        self.info.setText(note)
        self.health.refresh()
        self.updated.emit()

    def open_check(self, key, passage=None):
        if key in self.checks and not self.host.diagnostics.worker:
            self.host.diagnostics.show_advisor(
                prepared=self.results["advisor"], focus=self.by_id[key], passage=passage
            )
            self.draw()

    def open(self, row, col):
        action = self.actions.get((row, col))
        if not action or not self.isVisible():
            return
        kind, value = action
        h = self.host
        results = self.results
        if kind == "settings":
            h.tabs.setCurrentWidget(h.settings)
            h.raw_settings.clearSelection()
            for item in h.raw_settings.findItems(value, Qt.MatchFlag.MatchExactly):
                if item.column() == 0:
                    h.raw_settings.selectRow(item.row())
                    h.raw_settings.scrollToItem(item)
                    break
            return
        panel = {"events": h.events_panel, "noise": h.noise, "tracking": h.pid}.get(
            kind, h.diagnostics
        )
        if panel.worker:
            self.info.setText(
                i18n.text(
                    "Calculation in progress in the source view. Retry at the end of the calculation."
                )
            )
            return
        if kind == "advisor":
            h.diagnostics.show_advisor(prepared=results["advisor"], focus=value)
            self.draw()
            return
        if kind == "tracking":
            panel.reset_filters()
            panel.display(results[kind])
            panel.table.selectRow(value)
            panel.prepare()
            data = h.explorer.plot.traces
            if data is not None:
                t = results[kind]
                ref = Selection(
                    t.start_us,
                    t.end_us,
                    (),
                    value,
                    i18n.text("PID tracking"),
                    (f"setpoint[{value}]", f"gyroADC[{value}]"),
                )
                h.explorer.restore(ref.encode(data))
            panel.update_preview()
        elif kind == "noise":
            report, bands = results["diagnostics"]
            low, high, _ = bands[self.band.currentIndex()][value]
            panel.prepare()
            h.explorer.show_frames(0, h.explorer.session["frames"])
            panel.show_acro(report.spectra[value], low, high)
        elif kind == "events":
            timeline, counts, _ = results[kind]
            panel.result = timeline
            panel.reset()
            panel.reload_reviews()
            panel.axis.setCurrentIndex(panel.axis.findData(value))
            panel.kind.setCurrentIndex(panel.kind.findData("stop"))
            panel.review_filter.setCurrentIndex(panel.review_filter.findData("active"))
            for i, e in enumerate(panel.rows):
                if e.anchor == counts[value].anchor:
                    panel.grid.selectRow(i)
                    break
        else:
            self.open_diagnostics(value, kind == "coverage")
            return
        h.tabs.setCurrentWidget(panel)

    def open_diagnostics(self, value=None, coverage=False):
        h = self.host
        panel = h.diagnostics
        if panel.worker:
            h.tabs.setCurrentWidget(panel)
            return
        results = self.results
        panel.result = results["diagnostics"][0]
        stops = results.get("advisor", (None, {}))[1]
        panel.pool = Pool(h.explorer.session, tuple(stops.values())) if stops else None
        for key, box in panel.filters.items():
            box.setCurrentIndex(box.findData(value) if key == "axis" and value else 0)
        panel.hidden.setChecked(False)
        panel.refresh()
        if panel.rows:
            panel.grid.selectRow(0)
        if coverage:
            panel.coverage()
            return
        h.tabs.setCurrentWidget(panel)
