"""Guided checks on the active Acro session, backed by the existing Advisor plan."""

import numpy as np
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..analysis.diagnostics import filter_tests
from ..analysis.health import PRIORITIES
from .advisor import METRICS, RULE_NAMES, reason
from .effort import RULES as EFFORT_RULES
from .effort import review_text
from .events import NAMES
from .health import badge, card
from .navigation import caption
from .robustness import peak_summary, trial_note
from .series import Series
from .stop_plot import StopPlot, number
from .welcome import paragraph

STATUS = {
    "recommended": (i18n.text("To be considered"), "warn"),
    "confirm": (i18n.text("To be confirmed"), "warn"),
    "blocked": (i18n.text("Check prerequisites"), "warn"),
    "optional": (i18n.text("Optional"), "blue"),
    "clear": (i18n.text("No issues detected"), "good"),
    "insufficient": (i18n.text("Insufficient data"), "neutral"),
    "pending": (i18n.text("Pending"), "neutral"),
}
COUNTS = {
    "rpm_classes": i18n.text("speed ranges with persistent vibration"),
    "complete_stops": i18n.text("stops with a possible rebound"),
    "bins": i18n.text("frequencies with a deviation"),
    "flagged_rises": i18n.text("throttle rises with a measurable I term"),
}
ADVICE = {
    "notches.rpm": (
        i18n.text("Harmonics of the RPM filter"),
        i18n.text(
            "Compare the peaks on the three axes and check the number of declared poles."
        ),
        i18n.text("Motors running at close speeds can produce the same peak."),
    ),
    "motors.low": (
        i18n.text("Motor output limit"),
        i18n.text(
            "Check if the control also reaches its limit during other low throttle stops."
        ),
        i18n.text("When throttle is cut off, a minimum control may be normal."),
    ),
    "pid.stop": (
        i18n.text("P gain"),
        i18n.text(
            "Compare several similar stops. Check the setpoint and the motor limits."
        ),
        i18n.text(
            "A movement on another axis can mimic a rebound. P gain alone is not enough to explain the cause."
        ),
    ),
    "filters.gyro": (
        i18n.text("Gyro low-pass filter 2"),
        i18n.text("Compare the measured time with the noise and the active filters."),
        i18n.text("The signals may also be offset in time."),
    ),
    "filters.attenuation": (
        i18n.text("Gyro low-pass filter 2"),
        i18n.text(
            "Compare the vibrations before and after filtering on several passages."
        ),
        i18n.text("There is no single frequency to isolate the effect of this filter."),
    ),
    "feedforward.attack": (
        "Feedforward",
        i18n.text(
            "Compare the beginning of several maneuvers and the drone’s response."
        ),
        i18n.text("RC smoothing can also affect the command."),
    ),
    "transients.relax": (
        "I-Term Relax",
        i18n.text(
            "Check the movements of the stick and the I term during the throttle recovery."
        ),
        i18n.text("Vibration and turbulence can also explain the movement."),
    ),
    "yaw.feel": (
        i18n.text("Yaw response"),
        i18n.text("Specify the desired behaviour in the detailed controls."),
        i18n.text(
            "The feeling of rotation also depends on the actual tracking of the command."
        ),
    ),
}


def name(key):
    rule, _, axis = key.partition("/")
    return (
        (f"{RULE_NAMES.get(rule, i18n.text('Mechanical inspection'))} · {NAMES[axis]}")
        if axis in NAMES
        else i18n.text("Prior checking")
    )


def current(p):
    if p["state"] not in ("present", "zero", "disabled") or p["value"] is None:
        return i18n.text("Not provided")
    unit = p["unit"] if p["unit"] in ("Hz", "%") else ""
    return f"{p['value']} {unit}".strip() + (
        i18n.text(" (disabled)") if p["state"] == "disabled" else ""
    )


def target(plan, p, state):
    if state in ("confirm", "recommended") and p["state"] == "present":
        for row in plan.get("gains", {}).get("rows", ()):
            if (
                row["parameter"] == p["key"]
                and row["reason"] == "qualified"
                and row["current"] == p["value"]
                and (proposal := row["proposal"])
            ):
                return i18n.text("Trial {0} · range {1} to {2}").format(
                    f"{proposal['first_trial']}",
                    f"{proposal['lower']}",
                    f"{proposal['upper']}",
                )
    if p["state"] == "present":
        for row in (
            *plan.get("gains", {}).get("rows", ()),
            *plan.get("filters", {}).get("stages", ()),
        ):
            h = row.get("hypothesis")
            if h and h["parameter"] == p["key"] and h["current"] == p["value"]:
                unit = " Hz" if h["unit"] == "Hz" else ""
                return i18n.text("Low confidence · {0}{1} ({2}) · unvalidated").format(
                    f"{h['value']}", f"{unit}", f"{h['delta']:+d}"
                )
    return i18n.text("No targets validated")


class CaseStrip(QWidget):
    """Individual stop outcomes, or aggregate proportion for non-event checks."""

    def __init__(self, picker):
        super().__init__()
        self.picker = picker
        self.setFixedHeight(28)
        self.hits = []
        self.ratio = 0

    def show_cases(self, check, report):
        self.hits = [report["passages"][pid]["hit"] for pid in check["passage_ids"]]
        self.ratio = check["count"] / max(1, check["eligible"])
        self.setVisible(
            bool(check["eligible"])
            and check["basis"] in COUNTS
            and check["basis"] != "flagged_rises"
        )
        self.setToolTip(
            i18n.text("Each bar corresponds to a stop. Click to change passage.")
            if self.hits
            else i18n.text("Share of cases that meet the criterion.")
        )
        self.setCursor(
            Qt.CursorShape.PointingHandCursor
            if self.hits
            else Qt.CursorShape.ArrowCursor
        )
        self.update()

    def mousePressEvent(self, event):
        if self.hits and event.button() == Qt.MouseButton.LeftButton:
            index = int(event.position().x() * len(self.hits) / self.width())
            self.picker.setCurrentIndex(min(index, len(self.hits) - 1))

    def paintEvent(self, event):
        with QPainter(self) as painter:
            if not self.hits:
                painter.fillRect(0, 8, self.width(), 10, QColor("#35455c"))
                painter.fillRect(
                    0, 8, round(self.ratio * self.width()), 10, QColor("#ffb567")
                )
                return
            width = self.width() / len(self.hits)
            for i, hit in enumerate(self.hits):
                painter.fillRect(
                    round(i * width),
                    2,
                    max(1, int(width) - 4),
                    19,
                    QColor("#ffb567" if hit else "#465571"),
                )
                if i == self.picker.currentIndex():
                    painter.fillRect(
                        round(i * width),
                        24,
                        max(1, int(width) - 4),
                        3,
                        QColor("#8fbeff"),
                    )


class EvidencePlot(StopPlot):
    marker = None

    def tick_label(self, value):
        return f"{value:.0f} {self.unit}"

    def background_guides(self, p, left, width, start, end):
        if self.marker is not None and start <= self.marker <= end and end > start:
            x = int(left + width * (self.marker - start) / (end - start))
            p.fillRect(x - 2, 0, 4, self.height() - 26, QColor("#547ab0"))

    def show_measurement(self, results, check, proofs, passage):
        self.marker = None
        rule = check["rule_id"]
        axis = check["scope"]["axis"]
        orange = "#ffb567"
        blue = "#77afff"
        if passage:
            event = next(
                (
                    e
                    for e in results["events"][0].events
                    if e.axis == axis
                    and e.kind == "stop"
                    and e.anchor == passage["anchor"]
                ),
                None,
            )
            if event and event.response:
                r = event.response
                t = r.trace
                self.marker = 0
                if rule == "motors.low" and t.motors:
                    motors = np.stack(list(t.motors.values()))
                    self.display(
                        [
                            Series(t.time_ms, (motors.max(0),), orange),
                            Series(t.time_ms, (motors.min(0),), blue),
                        ],
                        (i18n.text("Output%"),),
                        "ms",
                        "",
                    )
                    return (
                        i18n.text("Motor commands"),
                        i18n.text(
                            "Orange · maximum Blue · minimum 0 ms · return to neutral"
                        ),
                    )
                # Keep the native samples up to the exact endpoint used by measure().
                sl = (t.time_ms >= -100) & (t.time_ms < r.duration_ms)
                times = np.r_[t.time_ms[sl], r.duration_ms]
                gyro = event.direction * np.r_[t.gyro[sl], t.end_gyro]
                command = event.direction * np.r_[t.target[sl], t.end_target]
                peak = None
                if passage["hit"] and rule == "pid.stop" and r.inverse_ms is not None:
                    peak = (
                        r.inverse_ms,
                        -r.inverse_dps,
                        (
                            i18n.text("Inverse peak · {0} °/s").format(
                                f"{number(r.inverse_dps)}"
                            )
                        ),
                    )
                if np.isfinite(gyro).all() and np.isfinite(command).all():
                    self.stops(
                        [
                            Series(times, (gyro,), orange),
                            Series(times, (command,), blue, dashed=True),
                        ],
                        (i18n.text("Drone"), i18n.text("Setpoint")),
                        peak,
                    )
                    return (
                        i18n.text("What’s going on at the stop?"),
                        "",
                    )
                self.display([], (), "", "")
                return "", ""
        if "frequency" in proofs:
            report = results["diagnostics"][0]
            spec = report.spectra.get(axis)
            self.marker = proofs["frequency"]["value"]
            if spec and rule == "notches.rpm":
                finding = next(
                    (
                        c
                        for c in report.cards
                        if c.axis == axis
                        and c.family == "mechanical"
                        and c.rule == "h1"
                    ),
                    None,
                )
                if finding:
                    n = spec.windows
                    power = n.psd[finding.proofs[0].row]
                    self.display(
                        [
                            Series(
                                n.frequency,
                                (10 * np.log10(np.maximum(power, 1e-15)),),
                                orange,
                            )
                        ],
                        ("PSD · dB",),
                        "Hz",
                        "",
                    )
                    return (
                        i18n.text("Where’s the vibration?"),
                        (
                            i18n.decimal(
                                i18n.text(
                                    "Spectrum of the gyro · reference {0} Hz on the selected passage"
                                ).format(f"{self.marker:.1f}")
                            )
                        ),
                    )
            if spec and spec.pair and rule.startswith("filters."):
                key = "delay" if rule == "filters.gyro" else "attenuation"
                _, mask, values, unit, _ = next(
                    t for t in filter_tests(spec.pair) if t[0] == key
                )
                first, last = np.flatnonzero(mask)[[0, -1]]
                span = slice(first, last + 1)
                self.display(
                    [
                        Series(
                            spec.pair.frequency[span],
                            (np.where(mask, values, np.nan)[span],),
                            blue,
                        )
                    ],
                    (unit,),
                    "Hz",
                    "",
                )
                return (
                    i18n.text("Effect of filtering"),
                    i18n.text("Signal delay according to frequency")
                    if key == "delay"
                    else i18n.text("Noise reduction by frequency"),
                )
        self.display([], (), "", "")
        return i18n.text("What does the flight show?"), ""


class GuidedAdvisor(QScrollArea):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.panel = host.dashboard
        self.generation = -1
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(16)
        toolbar = QHBoxLayout()
        layout.addLayout(toolbar)
        self.position = caption("", "step")
        toolbar.addWidget(self.position)
        self.picker = QComboBox()
        self.picker.setObjectName("checkPicker")
        self.picker.setAccessibleName(i18n.text("Tuning Advisor check"))
        self.picker.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.picker.currentIndexChanged.connect(self.draw)
        toolbar.addWidget(self.picker, 1)
        self.actions = QHBoxLayout()
        toolbar.addLayout(self.actions)
        self.asymmetry = QPushButton(i18n.text("Compare directions"))
        self.asymmetry.setToolTip(
            i18n.text("Compare positive and negative flight stops in free Acro")
        )
        self.asymmetry.clicked.connect(self.open_asymmetry)
        self.actions.addWidget(self.asymmetry)
        self.propwash = QPushButton(i18n.text("Propwash"))
        self.propwash.setToolTip(
            i18n.text("Examine oscillations after throttle variation in free Acro")
        )
        self.propwash.clicked.connect(self.open_propwash)
        self.actions.addWidget(self.propwash)
        self.proofs = QPushButton(i18n.text("See the evidence..."))
        self.proofs.clicked.connect(self.open_proofs)
        self.actions.addWidget(self.proofs)
        self.empty = paragraph("")
        layout.addWidget(self.empty)
        self.back = QPushButton(i18n.text("Back to summary"))
        self.back.clicked.connect(lambda: host.tabs.setCurrentWidget(host.summary))
        layout.addWidget(self.back, 0, Qt.AlignmentFlag.AlignLeft)
        self.content = QWidget()
        layout.addWidget(self.content, 1)
        sections = QVBoxLayout(self.content)
        sections.setContentsMargins(0, 0, 0, 0)
        sections.setSpacing(18)
        self.top = QHBoxLayout()
        self.top.setSpacing(18)
        sections.addLayout(self.top, 1)
        left = card(self.top, "", 5)
        self.title = left.itemAt(0).widget()
        self.legend = caption("", "muted")
        self.legend.setWordWrap(True)
        left.addWidget(self.legend)
        self.requirement = paragraph("")
        left.addWidget(self.requirement)
        self.plot = EvidencePlot()
        self.trace_bar = QWidget()
        self.trace_bar.setObjectName("traceBar")
        self.trace_bar.setStyleSheet("QWidget#traceBar {background:transparent;}")
        bar = QHBoxLayout(self.trace_bar)
        bar.setContentsMargins(0, 0, 0, 0)
        for text, color in (
            (i18n.text("━ Drone"), "#ffb567"),
            (i18n.text("━ Setpoint"), "#77afff"),
        ):
            tag = caption(text, "entryTitle")
            tag.setStyleSheet(f"color:{color}")
            bar.addWidget(tag)
        bar.addStretch()
        bar.addWidget(self.plot.zoom)
        left.addWidget(self.trace_bar)
        left.addWidget(self.plot, 1)
        self.time_label = caption(
            i18n.text(
                "Time since return to neutral (ms) · Positive maneuver direction"
            ),
            "muted",
        )
        self.time_label.setWordWrap(True)
        left.addWidget(self.time_label)
        self.explanation = paragraph("")
        left.addWidget(self.explanation)
        right = card(self.top, "", 3)
        self.status = right.itemAt(0).widget()
        self.status.setObjectName("healthTag")
        right.setAlignment(self.status, Qt.AlignmentFlag.AlignLeft)
        self.total = caption("", "pageTitle")
        right.addWidget(self.total)
        self.basis = paragraph("")
        right.addWidget(self.basis)
        self.stops = QComboBox()
        self.stops.setAccessibleName(i18n.text("Displayed stop"))
        self.stops.currentIndexChanged.connect(self.trace)
        self.strip = CaseStrip(self.stops)
        right.addWidget(self.strip)
        right.addWidget(self.stops)
        self.metrics = paragraph("")
        right.addWidget(self.metrics)
        self.median = caption("", "entryTitle")
        self.median.setWordWrap(True)
        right.addWidget(self.median)
        self.reading = QPushButton(i18n.text("How do I read these measures?"))
        self.reading.setObjectName("learn")
        self.reading.clicked.connect(self.explain_stops)
        right.addWidget(self.reading, 0, Qt.AlignmentFlag.AlignLeft)
        right.addStretch()
        self.confidence = caption("", "muted")
        self.confidence.setWordWrap(True)
        right.addWidget(self.confidence)
        sections.addWidget(
            caption(
                i18n.text("What to check first?"),
                "cardTitle",
            )
        )
        self.bottom = QHBoxLayout()
        self.bottom.setSpacing(16)
        sections.addLayout(self.bottom)
        parameter = card(self.bottom, i18n.text("Betaflight setting"), 1)
        self.parameter = paragraph("")
        self.value = caption("", "title")
        self.goal = paragraph("")
        for label in (self.parameter, self.value, self.goal):
            parameter.addWidget(label)
        parameter.addStretch()
        step = card(self.bottom, i18n.text("Next step"), 1)
        self.advice = paragraph("")
        step.addWidget(self.advice)
        self.parent_check = QPushButton(i18n.text("See the prerequisites →"))
        self.parent_check.clicked.connect(lambda: self.focus(self.parent_key))
        step.addWidget(self.parent_check, 0, Qt.AlignmentFlag.AlignLeft)
        step.addStretch()
        risk = card(
            self.bottom,
            i18n.text("Other possible explanation"),
            1,
        )
        self.risk = paragraph("")
        risk.addWidget(self.risk)
        risk.addStretch()
        self.effort = paragraph("")
        sections.addWidget(self.effort)
        self.incident = paragraph("")
        sections.addWidget(self.incident)
        self.show_peak = QPushButton(i18n.text("Show peak in curves"))
        self.show_peak.clicked.connect(self.open_peak)
        sections.addWidget(self.show_peak)
        self.panel.updated.connect(self.refresh)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange_actions()
        for row in (self.top, self.bottom):
            row.setDirection(
                QHBoxLayout.Direction.TopToBottom
                if event.size().width() < 865
                else QHBoxLayout.Direction.LeftToRight
            )

    def arrange_actions(self):
        buttons = (self.asymmetry, self.propwash, self.proofs)
        # Allow for the dropdown arrow, scrollbar and spacing between controls.
        width = self.position.sizeHint().width() + 80
        width += sum(button.sizeHint().width() for button in buttons)
        metrics = self.picker.fontMetrics()
        width += max(
            (
                metrics.horizontalAdvance(self.picker.itemText(i))
                for i in range(self.picker.count())
            ),
            default=0,
        )
        self.actions.setDirection(
            QHBoxLayout.Direction.TopToBottom
            if self.viewport().width() < width
            else QHBoxLayout.Direction.LeftToRight
        )

    def refresh(self):
        d = self.panel
        old = self.picker.currentData() if self.generation == d.generation else None
        if self.generation != d.generation:
            with QSignalBlocker(self.stops):
                self.stops.clear()
        self.generation = d.generation
        with QSignalBlocker(self.picker):
            self.picker.clear()
            for key, status in d.checks.items():
                self.picker.addItem(f"{name(key)}   ·   {STATUS[status][0]}", key)
            if old in d.checks:
                self.picker.setCurrentIndex(self.picker.findData(old))
        self.draw()

    def focus(self, key):
        if key in self.panel.checks:
            self.picker.setCurrentIndex(self.picker.findData(key))
            self.verticalScrollBar().setValue(0)

    def open_propwash(self):
        from .propwash import Propwash

        self.examine(Propwash)

    def open_asymmetry(self):
        from .asymmetry import Asymmetry

        self.examine(Asymmetry)

    def examine(self, dialog):
        session = self.host.explorer.session
        if session:
            check = self.panel.by_id.get(self.picker.currentData(), {})
            axis = check.get("scope", {}).get("axis")
            selection = dialog(self, self.host.cache, session, axis).run_analysis()
            if selection:
                self.host.guided_settings.from_evidence(*selection)

    def open_proofs(self):
        key = self.picker.currentData()
        if key:
            self.panel.open_check(key, self.stops.currentData())
        else:
            self.host.open_advisor()

    def open_peak(self):
        plan = self.panel.results["advisor"][0]["plan"]
        self.host.tabs.setCurrentWidget(self.host.explorer)
        self.host.explorer.restore(plan["robustness"]["peak"]["reference"])

    def settings(self):
        w = self.host
        key = self.picker.currentData()
        w.tabs.setCurrentWidget(w.settings)
        w.raw_settings.clearSelection()
        if key:
            w.guided_settings.focus(key)
            source = self.panel.by_id[key]["parameters"][0]["key"].split(".")[0]
            for i in range(w.raw_settings.rowCount()):
                if w.raw_settings.item(i, 0).text() == source:
                    w.raw_settings.selectRow(i)
                    w.raw_settings.scrollToItem(w.raw_settings.item(i, 0))
                    break

    def draw(self):
        d = self.panel
        key = self.picker.currentData()
        ready = key in d.checks
        self.content.setVisible(ready)
        self.empty.setVisible(not ready)
        self.back.setVisible(not ready)
        self.picker.setVisible(ready)
        self.propwash.setEnabled(bool(self.host.explorer.session))
        self.asymmetry.setEnabled(bool(self.host.explorer.session))
        self.proofs.setEnabled(
            not self.host.diagnostics.worker and "advisor" in d.results
        )
        if not ready:
            self.position.setText(i18n.text("Tuning Advisor").upper())
            self.arrange_actions()
            self.empty.setText(
                i18n.text(
                    "All controls are hidden. Open the evidence to re-display them."
                )
                if "advisor" in d.results
                else d.guidance()
            )
            self.plot.display([], (), "", "")
            return
        self.position.setText(
            i18n.text("CHECK {0} / {1}").format(
                f"{self.picker.currentIndex() + 1}", f"{self.picker.count()}"
            )
        )
        self.picker.setToolTip(self.picker.currentText())
        self.arrange_actions()
        report = d.results["advisor"][0]
        check = d.by_id[key]
        rule = check["rule_id"]
        state = d.checks[key]
        badge(self.status, *STATUS[state])
        title, advice, risk = ADVICE[rule]
        p = check["parameters"][0]
        self.parameter.setText(f"{title} · {p['key']}")
        self.value.setText(i18n.text("Current · ") + current(p))
        self.goal.setText(target(report["plan"], p, state))
        review = (
            report["plan"].get("effort", {}).get(check["scope"]["axis"])
            if rule in EFFORT_RULES
            else None
        )
        self.effort.setVisible(bool(review))
        self.effort.setText(review_text(review))
        self.effort.setToolTip(review_text(review, details=True))
        plan = report["plan"]
        summary = peak_summary(plan, key)
        note = trial_note(plan, p["key"])
        self.incident.setText("\n".join(filter(None, (summary, note))))
        self.incident.setVisible(bool(summary or note))
        self.show_peak.setVisible(bool(summary))
        self.risk.setText(risk)
        blockers = report["plan"]["checks"][key]["blocked_by"]
        self.parent_key = next((k for k in blockers if k in d.checks), None)
        self.parent_check.setVisible(bool(self.parent_key))
        if blockers:
            advice = i18n.text("First check the following points.\n") + "\n".join(
                "• " + name(k) for k in blockers
            )
        elif state in ("insufficient", "pending"):
            advice = i18n.text("Keep the current setting. ") + {
                "no_excited_coherent_bin": i18n.text(
                    "Compare another flight where the two gyro signals are recorded."
                ),
                "few_stops": i18n.text("Record several comparable stops on this axis."),
                "pilot_objective_required": i18n.text(
                    "Choose a yaw objective from the detailed evidence."
                ),
                "missing_erpm": i18n.text("Check that motor speeds are recorded."),
            }.get(
                check["reason"],
                i18n.text("Consult the prerequisites in the detailed evidence."),
            )
        elif state == "clear":
            advice = i18n.text("No justified changes in the cases assessed.")
        self.advice.setText(advice)
        n = check["eligible"]
        self.total.setText(
            (i18n.text("{0} out of {1}").format(f"{check['count']}", f"{n}"))
            if n
            else "—"
        )
        basis = COUNTS.get(
            check["basis"],
            i18n.text("cases identified among assessable cases"),
        )
        if rule == "motors.low":
            basis = i18n.text("Low-throttle stops at the motor limit")
        if rule == "yaw.feel":
            basis = i18n.text("evaluable radio intervals")
        self.basis.setText(basis if n else i18n.text("No cases assessed"))
        self.confidence.setText(
            i18n.text("Measurement confidence · ")
            + (
                i18n.text("limited")
                if check["observation_confidence"] == "limited"
                else i18n.text("insufficient")
            )
        )
        old_passage = self.stops.currentData()
        with QSignalBlocker(self.stops):
            self.stops.clear()
            for pid in check["passage_ids"]:
                event = report["passages"][pid]
                seconds = (
                    event["at_us"] - self.host.explorer.session["first_us"]
                ) / 1e6
                self.stops.addItem(
                    (i18n.decimal(f"{seconds:.2f} s · "))
                    + (
                        i18n.text("present criterion")
                        if event["hit"]
                        else i18n.text("criteria absent")
                    ),
                    pid,
                )
            if old_passage in check["passage_ids"]:
                self.stops.setCurrentIndex(self.stops.findData(old_passage))
        self.stops.setVisible(bool(self.stops.count()))
        self.median.hide()
        self.reading.setVisible(rule == "pid.stop" and bool(n))
        if rule == "pid.stop" and n and "events" in d.results:
            anchors = {
                report["passages"][pid]["anchor"] for pid in check["passage_ids"]
            }
            ratios = [
                100 * e.response.inverse_dps / e.amplitude
                for e in d.results["events"][0].events
                if e.kind == "stop"
                and e.axis == check["scope"]["axis"]
                and e.anchor in anchors
                and e.response
                and e.response.complete
                and e.amplitude > 0
            ]
            if len(ratios) == n and np.isfinite(ratios).all():
                self.median.setText(
                    i18n.text("Median inverse peak · {0} % of setpoint").format(
                        f"{number(np.median(ratios))}"
                    )
                )
                self.median.show()
        self.strip.show_cases(check, report)
        self.trace()

    def explain_stops(self):
        QMessageBox.information(
            self,
            i18n.text("Review stops"),
            i18n.text(
                "Each bar represents a complete stop. Orange bars indicate a reversal with no opposing stick input at the peak.\n\nAt 0 ms, the setpoint returns to neutral. The tinted area shows the first 60 milliseconds. Below zero, the drone rotates in the opposite direction to the maneuver. Hover over the curve or use the arrow keys to read both rotation rates.\n\nThe reverse peak and RMS error describe the selected stop. For each complete stop, we divide the reverse peak by the peak setpoint. The percentage is the median of these ratios, including stops without a detected rebound.\n\nBefore / After uses only paired stops and a shorter window, so its numbers may differ."
            ),
        )

    def trace(self):
        d = self.panel
        key = self.picker.currentData()
        check = d.by_id[key]
        report = d.results["advisor"][0]
        passage = report["passages"].get(self.stops.currentData())
        measures = (
            passage["measures"]
            if passage
            else [report["evidence"][k] for k in check["evidence_ids"]]
        )
        self.strip.update()
        self.metrics.setText(
            "\n".join(
                (
                    i18n.decimal(f"{METRICS[m['key']]} · {m['value']:.2f} {m['unit']}")
                ).replace("deg/s", "°/s")
                for m in measures
            )
        )
        title, legend = self.plot.show_measurement(
            d.results, check, {m["key"]: m for m in measures}, passage
        )
        self.title.setText(title)
        self.legend.setText(legend)
        self.legend.setVisible(bool(legend))
        self.trace_bar.setVisible(bool(self.plot.names))
        self.time_label.setVisible(bool(self.plot.names))
        self.plot.setVisible(bool(self.plot.lines))
        self.requirement.setVisible(not self.plot.lines)
        if not self.plot.lines:
            rule_info = next(
                rule for rule in report["rules"] if rule["rule_id"] == check["rule_id"]
            )
            self.title.setText(i18n.text("How do I interpret this control?"))
            self.requirement.setText(
                i18n.text("Objective · ")
                + rule_info["benefit"]
                + i18n.text("\n\nRequired data · ")
                + rule_info["required"]
            )
        rule = check["rule_id"]
        text = reason(check["reason"]) + "."
        if d.checks[key] in ("recommended", "confirm", "blocked"):
            text = PRIORITIES[rule][1]
        if passage and rule == "pid.stop":
            text = (
                i18n.text(
                    "The drone briefly rotates in the opposite direction. The marker shows the reverse peak after the stick returns to neutral."
                )
                if passage["hit"]
                else i18n.text(
                    "This stop does not meet the rebound criterion. Compare it to other stops."
                )
            )
        elif passage and rule == "motors.low":
            text = (
                i18n.text("A motor command reaches a limit on this stop.")
                if passage["hit"]
                else i18n.text("No limit detected on this stop.")
            )
        self.explanation.setText(text)
