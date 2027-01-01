"""Inspect a fresh session snapshot. Visibility is independent of evidence."""

import sqlite3
from functools import partial

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..advisor import inspect_session
from ..advisor.plan import identity
from ..analysis.chain import chain
from ..blackbox.firmware import TRYP
from ..blackbox.settings import AXES
from ..storage.annotations import exclude_pair
from .advanced import AdvancedPanel
from .effort import RULES as EFFORT_RULES
from .effort import review_text
from .events import NAMES, EventWorker
from .filter_advisor import FilterPanel
from .gains import GainsPanel
from .maneuvers import table
from .paired_stops import PairDialog
from .response import label
from .robustness import peak_summary, trial_note
from .stop_response import fill

RULE_NAMES = {
    "pid.stop": i18n.text("Rebound candidate"),
    "motors.low": i18n.text("Low throttle motors"),
    "notches.rpm": i18n.text("Motor harmonic"),
    "filters.gyro": i18n.text("Gyro delay"),
    "filters.attenuation": i18n.text("Gyro attenuation"),
    "transients.relax": i18n.text("Throttle increase"),
    "feedforward.attack": i18n.text("Feedforward at onset"),
    "yaw.feel": i18n.text("Yaw feel"),
}
STATES = {
    "recommended": i18n.text("Recommended"),
    "confirm": i18n.text("To be confirmed"),
    "blocked": i18n.text("Blocked", context="advisor"),
    "optional": i18n.text("Optional", context="advisor"),
    "clear": i18n.text("No deviation observed"),
    "pending": i18n.text("Calculation in progress"),
    "insufficient": i18n.text("Insufficient data"),
}
FAMILIES = {
    "notches": i18n.text("Mechanics and RPM"),
    "motors": i18n.text("Motors"),
    "filters": i18n.text("Filters"),
    "pid": "PID",
    "feedforward": i18n.text("Feedforward and RC"),
    "transients": i18n.text("Transitions"),
    "yaw": i18n.text("Feel"),
}
REGIMES = {
    "rpm": i18n.text("Motor speed"),
    "mixed": i18n.text("Mixed"),
    "low": i18n.text("Low throttle"),
    "rise": i18n.text("Recovery"),
}
PRIORITIES = {
    "recommended": i18n.text("First"),
    "confirm": i18n.text("Next", context="advisor"),
    "blocked": i18n.text("Pending"),
    "insufficient": i18n.text("Pending"),
    "optional": i18n.text("Preferences"),
    "clear": i18n.text("No issues detected"),
    "pending": i18n.text("Pending"),
}
ABSENT = {
    "no_source": i18n.text("No evaluable stop"),
    "not_applicable": i18n.text("Matching only to stops"),
    "source_unavailable": i18n.text("Source stop not available"),
    "no_qualified_response": i18n.text(
        "No comparable response among the top five candidates"
    ),
    "no_eligible_input": i18n.text("No admissible references in this session"),
}


METRICS = {
    "prominence_db": i18n.text("Prominence"),
    "width_hz": i18n.text("Width"),
    "contact_ms": i18n.text("Contact"),
    "margin_percent": i18n.text("Margin", context="advisor"),
    "delay_ms": i18n.text("Delay"),
    "coherence": i18n.text("Coherence"),
    "frequency": i18n.text("Frequency", context="advisor"),
    "attenuation_db": i18n.text("Attenuation"),
    "inverse_dps": i18n.text("Inverse peak"),
    "error_rms": i18n.text("RMS error"),
    "f_peak": i18n.text("F peak"),
    "attack_error": i18n.text("Attack error"),
    "i_delta": i18n.text("Change I"),
    "gyro_power": i18n.text("Power gyro"),
    "rc_p95": i18n.text("Range RC P95"),
}


REASONS = {
    "inspect_evidence": i18n.text("Check the evidence"),
    "no_deviation_in_scope": i18n.text("No deviation on assessable cases"),
    "unsupported_firmware": i18n.text("Version of firmware outside perimeter"),
    "unknown_firmware": i18n.text("Unknown firmware version"),
    "invalid_clock": i18n.text("Invalid clock"),
    "no_free_flight": i18n.text("No free Acro range"),
    "pilot_objective_required": i18n.text("Choosing a yaw objective"),
    "few_stops": i18n.text("Too few complete stops"),
    "no_low_stop_with_motors": i18n.text(
        "No complete low throttle stop with motor measurements"
    ),
    "no_complete_stop": i18n.text("No complete stop"),
    "missing_gyro_pair": i18n.text("Pair of gyro signals unavailable"),
    "no_coherent_delay": i18n.text("Unmeasurable delay"),
    "no_excited_coherent_bin": i18n.text("No coherent bin with sufficient excitation"),
    "no_persistent_h1": i18n.text("No persistent harmonics"),
    "missing_erpm": i18n.text("Motor telemetry unavailable"),
    "no_qualified_rise": i18n.text("No qualifying throttle increase"),
    "missing_i_term": i18n.text("Term I absent"),
    "incomplete_i_term": i18n.text("Incomplete term I"),
    "missing_tracking": i18n.text("Tracking unavailable"),
    "missing_rc_changes": i18n.text("Insufficient RC variations"),
    "missing_active_f_or_attack": i18n.text(
        "Feedforward or setpoint transition unavailable"
    ),
    "no_active_f_at_attack": i18n.text("Inactive advance on the front"),
}


def simulator_notice(session):
    if session.get("family") == TRYP:
        return i18n.text("TRYP FPV · Test these settings in the simulator only.")
    return ""


def reason(code):
    state, _, field = code.partition(":")
    if field:
        title = {
            "disabled": i18n.text("deactivated"),
            "missing": "absent",
            "invalid": i18n.text("invalid"),
            "ambiguous": "ambigu",
            "zero": i18n.text("zero", context="advisor"),
        }.get(state, state)
        return i18n.text("Parameter {0} {1}").format(f"{field}", f"{title}")
    return REASONS.get(code, code)


def measures(rows):
    return " · ".join(f"{METRICS[p['key']]} {p['value']:.3f} {p['unit']}" for p in rows)


def parameter_text(p):
    units = {
        "raw": i18n.text("raw"),
        "count": i18n.text("count"),
        "bool": i18n.text("Boolean"),
        "poles": i18n.text("poles"),
        "enum": "mode",
    }
    if p["value"] is None:
        return reason(f"{p['state']}:{p['key']}")
    return f"{p['key']} = {p['value']} ({units.get(p['unit'], p['unit'])})"


class AdvisorDialog(QDialog):
    def __init__(self, panel, prepared=None, focus=None, selected=False):
        super().__init__(panel)
        self.panel = panel
        self.explorer = panel.explorer
        self.session = self.explorer.session
        self.settings = panel.settings
        self.target = None
        self.resume = None
        self.worker = None
        self.setWindowTitle(
            i18n.text("Tuning Advisor · {0} · Session {1} · Free Acro").format(
                f"{self.session.get('file', '')}", f"{self.session.get('index', 1)}"
            )
        )
        self.resize(1130, 790)
        self.stage = next(
            (
                s
                for s in chain(self.session).stages
                if s.key == "gyro_lpf2" and s.modeled
            ),
            None,
        )
        layout = QVBoxLayout(self)
        self.summary = label()
        self.summary.setObjectName("eyebrow")
        layout.addWidget(self.summary)
        shared = QHBoxLayout()
        layout.addLayout(shared)
        self.pages = QTabWidget()
        layout.addWidget(self.pages, 1)
        self.gains = GainsPanel(self)
        self.pages.addTab(self.gains, i18n.text("PID and feedforward"))
        controls = QWidget()
        self.pages.addTab(controls, i18n.text("Checks"))
        self.filter_panel = FilterPanel(self)
        self.pages.addTab(self.filter_panel, i18n.text("Filters and RPM"))
        self.advanced = AdvancedPanel(self)
        self.pages.addTab(self.advanced, i18n.text("Throttle, I and RC"))
        self.overview = QWidget()
        self.pages.addTab(self.overview, i18n.text("Summary"))
        overview = QVBoxLayout(self.overview)
        self.verdict = label()
        self.verdict.setWordWrap(True)
        overview.addWidget(self.verdict)
        self.priorities = table(
            [
                i18n.text("Check"),
                i18n.text("Decision"),
                i18n.text("Prerequisite"),
            ]
        )
        overview.addWidget(self.priorities, 1)
        self.priorities.cellDoubleClicked.connect(
            lambda i, _: self.follow(self.plan["order"][i])
        )
        self.inspect_button = QPushButton(i18n.text("Inspect selected check"))
        self.inspect_button.clicked.connect(
            lambda: self.follow(self.plan["order"][self.priorities.currentRow()])
        )
        overview.addWidget(self.inspect_button)
        self.pages.setCurrentWidget(self.overview)
        if focus:
            self.pages.setCurrentIndex(1)
        layout = QVBoxLayout(controls)
        filters = QHBoxLayout()
        layout.addLayout(filters)
        self.filters = []
        for title, items in (
            (i18n.text("All families", context="advisor"), FAMILIES),
            (i18n.text("All axes"), {a: NAMES[a] for a in AXES}),
            (i18n.text("All RPM ranges"), REGIMES),
            (
                i18n.text("All priorities"),
                {p: p for p in PRIORITIES.values()},
            ),
            (i18n.text("All states"), STATES),
        ):
            box = QComboBox()
            box.setAccessibleName(title)
            box.addItem(title, None)
            for value, name in items.items():
                box.addItem(name, value)
            (shared if title == i18n.text("All axes") else filters).addWidget(box)
            self.filters.append(box)
        self.objective = QComboBox()
        self.objective.addItem(i18n.text("Yaw · No objective"), None)
        for key, name in (
            ("preserve", i18n.text("Keep")),
            ("progressive", i18n.text("More progressive")),
            ("responsive", i18n.text("More reactive")),
        ):
            self.objective.addItem(name, key)
        filters.addWidget(self.objective)
        scope = QHBoxLayout()
        layout.addLayout(scope)
        self.selection = QComboBox()
        self.selection.addItem(i18n.text("Full session · Free Acro"), None)
        if self.explorer.plot.traces and self.explorer.strip.selection:
            a, b = self.explorer.strip.selection
            self.selection.addItem(
                (
                    i18n.text("Curves · frames [{0}, {1}[ · Free Acro").format(
                        f"{a}", f"{b}"
                    )
                ),
                (a, b),
            )
            if selected and (a, b) != (0, self.session["frames"]):
                self.selection.setCurrentIndex(1)
        if selected:
            self.filters[1].setCurrentIndex(1 + self.explorer.axis.currentIndex())
        shared.addWidget(self.selection, 1)
        self.blockers = QPushButton(i18n.text("Prerequisites and links"))
        self.dependencies = QMenu(self.blockers)
        self.blockers.setMenu(self.dependencies)
        scope.addWidget(self.blockers)
        self.trial = QPushButton(i18n.text("Static test · LPF 2 gyro..."))
        self.trial.clicked.connect(self.open_trial)
        scope.addWidget(self.trial)
        self.first = QPushButton(i18n.text("First check"))
        self.first.clicked.connect(self.open_first)
        scope.addWidget(self.first)
        for box in self.filters:
            box.currentIndexChanged.connect(self.refresh)
        self.filters[1].currentIndexChanged.connect(self.show_tables)
        self.objective.currentIndexChanged.connect(self.start)
        self.selection.currentIndexChanged.connect(self.start)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.status = label()
        top.addWidget(self.status, 1)
        self.hidden = QCheckBox(i18n.text("Include masked"))
        self.hidden.toggled.connect(self.refresh)
        top.addWidget(self.hidden)
        self.check = QPushButton(i18n.text("Before/after..."))
        self.check.clicked.connect(self.open_check)
        top.addWidget(self.check)
        self.toggle = QPushButton(i18n.text("Hide"))
        self.toggle.clicked.connect(self.mask)
        top.addWidget(self.toggle)
        self.grid = table(
            [
                i18n.text("Priority"),
                i18n.text("Check"),
                i18n.text("Axis"),
                i18n.text("RPM"),
                i18n.text("State"),
                i18n.text("Case/evaluable"),
                i18n.text("Counterexamples¹"),
            ]
        )
        self.grid.currentCellChanged.connect(self.select)
        layout.addWidget(self.grid, 1)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setMaximumHeight(155)
        layout.addWidget(self.detail)
        self.sources = QComboBox()
        self.sources.currentIndexChanged.connect(self.source_changed)
        self.witnesses = QComboBox()
        self.witnesses.currentIndexChanged.connect(self.witness_changed)
        for combo in (self.sources, self.witnesses):
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            combo.currentTextChanged.connect(combo.setToolTip)
            layout.addWidget(combo)
        row = QHBoxLayout()
        layout.addLayout(row)
        for key, title, action in (
            (
                "open_source",
                i18n.text("Source curves"),
                lambda: self.open_reference(self.sources),
            ),
            (
                "open_witness",
                i18n.text("Test curves"),
                lambda: self.open_reference(self.witnesses),
            ),
            ("compare", i18n.text("Compare A/B..."), self.compare_pair),
            (
                "exclude",
                i18n.text("Spread Pair"),
                self.exclude_selected,
            ),
        ):
            button = QPushButton(title)
            button.clicked.connect(action)
            row.addWidget(button)
            setattr(self, key, button)
        note = label()
        note.setText(
            i18n.text(
                "¹ Links to a comparable maneuver without the observed phenomenon. A maneuver can serve several times. Exploratory Controls in Free Acro. See the proposals in PID and feedforward."
            )
        )
        layout.addWidget(note)
        if prepared:
            self.present(prepared)
            if focus in self.rows:
                self.grid.selectRow(self.rows.index(focus))
        else:
            self.start()

    def present(self, prepared):
        self.report, self.stops = prepared
        self.rules = {r["rule_id"]: r for r in self.report["rules"]}
        self.plan = self.report["plan"]
        self.by_id = {identity(c): c for c in self.report["cards"]}
        self.refresh()
        self.show_tables()
        result = self.plan["synthesis"]
        lines = [
            (
                i18n.text(
                    "{0} · {1} → {2} to {3} {4} · Δ {5} to {6} · first test {7}"
                ).format(
                    f"{key}",
                    f"{p['current']}",
                    f"{p['lower']}",
                    f"{p['upper']}",
                    f"{p['unit']}",
                    f"{p['delta_lower']:+}",
                    f"{p['delta_upper']:+}",
                    f"{p['first_trial']}",
                )
            )
            + " "
            + trial_note(self.plan, key)
            for key, p in result["proposals"].items()
        ]
        if not lines:
            lines.append(
                i18n.text(
                    "No qualified range for this flight. The simulations of filters and TPAs remain theoretical."
                )
            )
        hints = [
            row["hypothesis"]
            for row in (*self.plan["gains"]["rows"], *self.plan["filters"]["stages"])
            if "hypothesis" in row
        ]
        if trial := self.plan.get("advanced", {}).get("hypothesis"):
            hints.append(trial)
        if hints:
            if notice := simulator_notice(self.session):
                lines.append(notice)
            lines.append(
                i18n.text(
                    "Low confidence · Review priority checks before testing these suggestions individually"
                )
            )
            lines.extend(
                f"{h['parameter']} · {h['current']} → {h['value']} {h['unit'] if h['unit'] in ('Hz', '%') else ''} ({h['delta']:+d})"
                + " "
                + trial_note(self.plan, h["parameter"])
                for h in hints
            )
        if summary := peak_summary(self.plan):
            lines.append(summary)
        if result["conflicts"]:
            lines.append(i18n.text("Conflicts · ") + ", ".join(result["conflicts"]))
        lines.append(
            i18n.text(
                "All axes and controls, including masked controls. A recommended inspection does not require any change."
            )
        )
        self.verdict.setText("\n".join(lines))
        fill(
            self.priorities,
            [
                [
                    self.describe(k),
                    STATES[item["status"]],
                    ", ".join(self.describe(b) for b in item["blocked_by"]) or "—",
                ]
                for k in self.plan["order"]
                for item in [self.plan["checks"][k]]
            ],
        )
        self.inspect_button.setEnabled(bool(self.plan["order"]))
        self.priorities.selectRow(0)

    def show_tables(self):
        if self.report:
            self.gains.present(self.report, self.filters[1].currentData())
            self.filter_panel.present(self.report, self.filters[1].currentData())
            self.advanced.present(self.report, self.filters[1].currentData())

    def start(self):
        if self.worker:
            return
        self.selection.setEnabled(False)
        self.objective.setEnabled(False)
        self.report = None
        self.priorities.setRowCount(0)
        self.inspect_button.setEnabled(False)
        self.verdict.setText(i18n.text("Analyzing session evidence…"))
        self.gains.clear()
        self.advanced.clear(i18n.text("Analyzing session evidence…"))
        self.filter_panel.clear(i18n.text("Analyzing session evidence…"))
        self.gains.title.setText(i18n.text("Analyzing session evidence…"))
        self.refresh()
        self.status.setText(i18n.text("Analyzing session evidence…"))
        self.worker = EventWorker(
            self.explorer,
            partial(
                inspect_session,
                objective=self.objective.currentData(),
                frames=self.selection.currentData(),
            ),
        )
        self.worker.finished.connect(self.complete)
        self.worker.start()

    def complete(self):
        job = self.worker
        self.worker = None
        job.deleteLater()
        self.selection.setEnabled(True)
        self.objective.setEnabled(True)
        if self.session is not self.explorer.session:
            self.reject()
        elif job.result:
            self.present(job.result)
        else:
            self.advanced.clear(job.error or i18n.text("Analysis not available"))
            self.filter_panel.clear(job.error or i18n.text("Analysis not available"))
            self.verdict.setText(job.error or i18n.text("Analysis not available"))
            self.gains.title.setText(job.error or i18n.text("Analysis not available"))
            self.status.setText(job.error or i18n.text("Analysis not available"))

    def done(self, result):
        if self.worker:
            self.worker.requestInterruption()
            self.worker.wait()
        super().done(result)

    def key(self, c):
        return f"{self.panel.prefix}advisor/{c['revision']}/hidden"

    def masked(self, c):
        return self.settings.value(self.key(c), False, type=bool)

    def mask(self):
        c = self.rows[self.grid.currentRow()]
        self.settings.setValue(self.key(c), not self.masked(c))
        self.settings.sync()
        self.refresh()
        if self.settings.status() != QSettings.Status.NoError:
            self.status.setText(i18n.text("Couldn’t keep the mask."))

    def refresh(self):
        previous = self.grid.currentRow()
        self.grid.setRowCount(0)
        self.select(-1)
        self.rows = []
        self.first.setEnabled(False)
        self.summary.clear()
        if not self.report:
            return
        lines = []
        selected = [box.currentData() for box in self.filters]
        for key in self.plan["order"]:
            c = self.by_id[key]
            decision = self.plan["checks"][key]
            status = decision["status"]
            regime = c["scope"]["regime"]
            fields = (
                c["rule_id"].split(".")[0],
                c["scope"]["axis"],
                regime,
                PRIORITIES[status],
                status,
            )
            if any(
                wanted and wanted != actual
                for wanted, actual in zip(selected, fields, strict=True)
            ):
                continue
            masked = self.masked(c)
            if masked and not self.hidden.isChecked():
                continue
            self.rows.append(c)
            ids = c["passage_ids"]
            links = [
                w["counterexample"]
                for k in ids
                for w in self.report["passages"][k]["witnesses"]
            ]
            lines.append(
                [
                    PRIORITIES[status],
                    RULE_NAMES[c["rule_id"]],
                    NAMES[c["scope"]["axis"]],
                    REGIMES[regime],
                    (i18n.text("Masked · ") if masked else "") + STATES[status],
                    f"{c['count']} / {c['eligible']}",
                    str(sum(links))
                    if links
                    else i18n.text("No reference")
                    if ids
                    else "—",
                ]
            )
        self.primary = next(
            (
                k
                for k in self.plan["order"]
                if self.plan["checks"][k]["action"] and not self.masked(self.by_id[k])
            ),
            None,
        )
        self.first.setEnabled(bool(self.primary))
        states = [v["status"] for v in self.plan["checks"].values()]
        title = (
            i18n.text("To be checked · ") + self.describe(self.primary)
            if self.primary
            else (
                i18n.text("No justified change in the conditions analysed")
                if self.plan["all_clear"]
                else i18n.text("No visible control usable")
            )
        )
        self.summary.setText(
            i18n.text(
                "{0}  ·  {1} with no deviation ·  {2} Blocked ·  {3} insufficient"
            ).format(
                f"{title}",
                f"{states.count('clear')}",
                f"{states.count('blocked')}",
                f"{states.count('insufficient')}",
            )
        )
        fill(self.grid, lines)
        if lines:
            self.grid.selectRow(max(0, min(previous, len(lines) - 1)))
            if self.resume:
                for i, c in enumerate(self.rows):
                    if self.resume in c["passage_ids"]:
                        self.grid.selectRow(i)
                        self.sources.setCurrentIndex(
                            c["passage_ids"].index(self.resume)
                        )
                        break
                self.resume = None
        self.status.setText(
            i18n.text("{0} / {1} maps · {2} separate checks before filtering").format(
                f"{len(lines)}",
                f"{len(self.report['cards'])}",
                f"{len(self.plan['controls'])}",
            )
        )

    def describe(self, key):
        name, axis = key.split("/")
        return f"{RULE_NAMES.get(name, i18n.text('Mechanical peak'))} · {NAMES[axis]}"

    def open_first(self):
        self.follow(self.primary)

    def follow(self, key):
        self.pages.setCurrentIndex(1)
        for box in self.filters:
            box.setCurrentIndex(0)
        card = self.by_id[key]
        if self.masked(card):
            self.hidden.setChecked(True)
        self.grid.selectRow(self.rows.index(card))

    def open_trial(self):
        from .trial import TrialDialog

        card = self.rows[self.grid.currentRow()]
        dialog = TrialDialog(self, self.session, self.stage, self.explorer)
        dialog.reference = self.sources.currentData() or ""
        dialog.axis.setCurrentIndex(AXES.index(card["scope"]["axis"]))
        dialog.refresh()
        dialog.exec()
        dialog.deleteLater()

    def open_check(self):
        card = self.rows[self.grid.currentRow()]
        self.verify_rule(card["scope"]["axis"], card["rule_id"])

    def verify_rule(self, axis, rule):
        from .checks import open_checks

        target = open_checks(
            self,
            self.explorer.cache,
            self.panel.sessions or [self.session],
            (self.session["sha256"], self.session["offset"]),
            AXES.index(axis),
            rule,
        )

        if target:
            self.reject()
            self.panel.open_proof.emit(target)

    def select(self, row, *_):
        self.check.setEnabled(
            row >= 0
            and self.selection.currentData() is None
            and self.rows[row]["status"] in ("review", "no_deviation")
        )
        self.check.setToolTip(
            i18n.text("Before/after cards require the entire session in Free Acro.")
        )
        self.trial.setEnabled(False)
        self.blockers.setEnabled(False)
        self.dependencies.clear()
        self.sources.clear()
        self.source_changed()
        self.detail.clear()
        self.toggle.setEnabled(row >= 0)
        if row < 0:
            return
        c = self.rows[row]
        rule = self.rules[c["rule_id"]]
        self.toggle.setText(
            i18n.text("Replay") if self.masked(c) else i18n.text("Hide")
        )
        key = identity(c)
        axis = c["scope"]["axis"]
        decision = self.plan["checks"][key]
        self.trial.setEnabled(bool(self.stage and c["rule_id"].startswith("filters.")))
        self.trial.setToolTip(
            i18n.text("Local variation on the selected evidence")
            if self.stage
            else i18n.text("LPF 2 gyro not modelable")
        )
        lines = [
            f"{rule['check']} {rule['alternative']}",
            f"{c['rule_id']} · v{c['rule_version']} · {reason(c['reason'])}",
        ]
        blockers = decision["blocked_by"]
        if blockers:
            lines.insert(
                0,
                i18n.text("Blocked · check first ")
                + ", ".join(self.describe(k) for k in blockers),
            )
            for parent in blockers:
                if parent in self.by_id:
                    self.dependencies.addAction(
                        self.describe(parent), partial(self.follow, parent)
                    )
        related = decision.get("related", [])
        if related:
            self.dependencies.addSection(i18n.text("Same setting"))
            for link in related:
                self.dependencies.addAction(
                    self.describe(link), partial(self.follow, link)
                )
        params = " · ".join(parameter_text(p) for p in c["parameters"])
        lines.append(params)
        if decision["status"] == "recommended":
            lines.insert(
                0,
                i18n.text("Recommended verification · no qualified modification"),
            )
        if len(decision["axes"]) > 1:
            lines.append(
                i18n.text(
                    "Common setting · roll, pitch and yaw · single parameter control"
                )
            )
        lines.extend(
            [
                (i18n.text("Prerequisites {0}").format(f"{rule['required']}")),
                (
                    i18n.text("Interest · {0} Counterparty · {1}").format(
                        f"{rule['benefit']}", f"{rule['tradeoff']}"
                    )
                ),
                i18n.text("Measurement confidence ")
                + (
                    i18n.text("limited")
                    if c["observation_confidence"] == "limited"
                    else i18n.text("insufficient")
                )
                + " · "
                + (
                    i18n.text("Exploratory control")
                    if decision["action"]
                    else i18n.text("No action proposed")
                )
                + " · Betaflight "
                + self.report["firmware_scope"],
            ]
        )
        if rpm := c.get("rpm_context"):
            lines.append(
                i18n.text("Mechanical speed calculated with {0} ({1})").format(
                    f"{rpm['poles']}", f"{rpm['source']}"
                )
            )
        if summary := peak_summary(self.plan, key):
            lines.append(summary)
            self.dependencies.addAction(
                i18n.text("Show peak in curves"),
                partial(self.jump, self.plan["robustness"]["peak"]["reference"]),
            )
        context = self.report["context"].get(axis, {})
        if c["rule_id"] in EFFORT_RULES and (
            review := self.plan.get("effort", {}).get(axis)
        ):
            lines.append(review_text(review, details=True))
            self.dependencies.addAction(
                i18n.text("Replay the longest Acro segment") + " ≥ 15 %",
                partial(self.jump, review["reference"]),
            )
        if c["rule_id"] == "pid.stop":
            if power := context.get("d_power"):
                lines.append(
                    i18n.text(
                        "D power 100–400 Hz · {0} units² · {1} windows · unqualified threshold"
                    ).format(f"{power['value']:.3g}", f"{power['windows']}")
                )
                self.dependencies.addAction(
                    i18n.text("D · first window"),
                    partial(self.jump, power["reference"]),
                )
            for peak in context.get("peaks", []):
                self.dependencies.addAction(
                    peak["detail"], partial(self.jump, peak["reference"])
                )
        self.blockers.setEnabled(not self.dependencies.isEmpty())
        self.detail.setPlainText("\n".join(lines))
        for key in c["passage_ids"]:
            p = self.report["passages"][key]
            state = i18n.text("Present", context="advisor") if p["hit"] else "absent"
            self.sources.addItem(
                (
                    i18n.text("Source: {0} · criterion {1} · {2}").format(
                        f"{self.time(p)}", f"{state}", f"{measures(p['measures'])}"
                    )
                ),
                p["reference"],
            )
        if not c["passage_ids"]:
            for key in c["evidence_ids"]:
                proof = self.report["evidence"][key]
                self.sources.addItem(
                    i18n.text("Source: ") + measures([proof]),
                    proof["reference"],
                )
            if not c["evidence_ids"]:
                self.sources.addItem(i18n.text("No measures available"))

    def time(self, p):
        return f"{(p['at_us'] - self.session['first_us']) / 1e6:.3f} s"

    def source_changed(self):
        self.witnesses.clear()
        self.witness_changed()
        self.open_source.setEnabled(bool(self.sources.currentData()))
        i = self.sources.currentIndex()
        if i < 0:
            return
        c = self.rows[self.grid.currentRow()]
        if not c["passage_ids"]:
            self.witnesses.addItem(ABSENT[c["witness_status"]])
            return
        p = self.report["passages"][c["passage_ids"][i]]
        self.origin = p
        if not p["witnesses"]:
            self.witnesses.addItem(ABSENT[p["witness_status"]])
        for w in p["witnesses"]:
            b = self.report["passages"][w["passage_id"]]
            title = (
                i18n.text("Counter-example")
                if w["counterexample"]
                else i18n.text("Reference")
            )
            self.witnesses.addItem(
                (
                    i18n.text("{0} · rank {1} · {2} · distance {3} · {4}").format(
                        f"{title}",
                        f"{w['rank']}",
                        f"{self.time(b)}",
                        f"{w['distance']:.5f}",
                        f"{measures(b['measures'])}",
                    )
                ),
                b["reference"],
            )

    def witness_changed(self):
        for button in (self.open_witness, self.compare, self.exclude):
            button.setEnabled(bool(self.witnesses.currentData()))

    def open_reference(self, combo):
        self.jump(combo.currentData())

    def jump(self, ref):
        self.target = ref
        self.accept()

    def pair(self):
        axis = self.rows[self.grid.currentRow()]["scope"]["axis"]
        w = self.origin["witnesses"][self.witnesses.currentIndex()]
        b = self.report["passages"][w["passage_id"]]
        return self.stops[axis, self.origin["anchor"]], self.stops[axis, b["anchor"]]

    def compare_pair(self):
        dialog = PairDialog(
            self, self.explorer.cache, [(self.session, s) for s in self.pair()]
        )
        dialog.exec()
        dialog.deleteLater()

    def exclude_selected(self):
        try:
            exclude_pair(self.explorer.cache, *self.pair(), True)
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.status.setText(str(exc))
            return
        self.resume = self.rows[self.grid.currentRow()]["passage_ids"][
            self.sources.currentIndex()
        ]
        self.panel.pairs_changed.emit()
        self.start()
