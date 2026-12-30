"""Local before/after inspections from Compare and Advisor."""

import json
import sqlite3

from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..advisor import verification as v
from ..blackbox.settings import AXES
from ..storage import checks
from ..storage.profiles import live_flights
from .advisor import METRICS, RULE_NAMES, reason
from .configuration import ConfigurationDialog, signed, title
from .events import NAMES
from .gains import METRIC_NAMES
from .maneuvers import table
from .response import label
from .stop_response import fill

METRIC = (
    METRIC_NAMES
    | METRICS
    | {
        "tracking": i18n.text("Tracking RMS · common classes"),
        "gyro": i18n.text("Gyro RMS · common band"),
    }
)
ERRORS = (ValueError, KeyError, OSError, sqlite3.Error)


def combo(row, caption):
    if caption:
        row.addWidget(QLabel(caption))
    box = QComboBox()
    box.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    box.currentTextChanged.connect(box.setToolTip)
    row.addWidget(box, 1)
    return box


def button(row, text, slot):
    b = QPushButton(text)
    b.clicked.connect(slot)
    row.addWidget(b)
    return b


class Job(QThread):
    def __init__(self, func, args, previous):
        super().__init__()
        self.func, self.args, self.previous = func, args, previous
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = self.func(*self.args, cancelled=self.isInterruptionRequested)
        except InterruptedError:
            self.error = i18n.text("Calculation cancelled")
        except ERRORS as exc:
            self.error = str(exc)


def describe(data):
    c = data["criteria"]
    lines = [
        c["check"],
        c["required"],
        c["tradeoff"],
        i18n.text("Pilot Note · ") + (c["note"] or "—"),
        i18n.text("Yaw objective ")
        + {
            "preserve": i18n.text("Keep"),
            "progressive": i18n.text("Progressive"),
            "responsive": i18n.text("Reagent"),
        }.get(c["objective"], i18n.text("Not specified"))
        if c["rule"] == "yaw.feel"
        else i18n.text("Free Acro · whole sessions"),
        (
            i18n.text("Adjustment examined · {0} · {1} · {2} · v{3}").format(
                f"{c['parameter']}",
                f"{NAMES[c['axis']]}",
                f"{c['rule']}",
                f"{data['a']['card']['rule_version']}",
            )
        ),
    ]
    if p := data["a"].get("proposal"):
        lines.append(
            i18n.text(
                "A · {0} → {1} to {2} {3} · Δ {4} to {5} · first test {6} · calibration {7} · minimum decrease {8}"
            ).format(
                f"{p['current']}",
                f"{p['lower']}",
                f"{p['upper']}",
                f"{p['unit']}",
                f"{p['delta_lower']:+}",
                f"{p['delta_upper']:+}",
                f"{p['first_trial']}",
                f"{p['calibration']}",
                f"{p['minimum_effect']:g}",
            )
        )
        lines.append(
            i18n.text("Tolerances of A · ")
            + ", ".join(
                f"{METRIC.get(k, k)} {limit:g}" for k, limit in p["tolerances"].items()
            )
        )
        if trial := data.get("summary", {}).get("trial"):
            status = {
                "unverified": i18n.text("not verified"),
                "inside": i18n.text("in range"),
                "outside": i18n.text("off the range"),
                "unchanged": i18n.text("unchanged"),
            }[trial["state"]]
            lines.append(
                "B · "
                + status
                + (f" · Δ {trial['delta']:+}" if trial["delta"] is not None else "")
            )
    for k in ("a", "b"):
        if k not in data:
            continue
        side = data[k]
        f = v.frozen_flight(side)
        card = side["card"]
        machine = (
            f"{f.snapshot.name} · {f.uid[:8]}"
            if f.uid and f.snapshot
            else i18n.text("not confirmed")
        )
        lines.extend(
            [
                (
                    f"{k.upper()} · {title(f)} · {machine} · {f.log['firmware'] or i18n.text('Firmware unknown')}"
                ),
                (
                    i18n.text(
                        "{0} · {1} / {2} case · session exclusions {3} · poles {4} ({5})"
                    ).format(
                        f"{reason(card['reason'])}",
                        f"{card['count']}",
                        f"{card['eligible']}",
                        f"{(side['excluded'] if side['excluded'] is not None else '—')}",
                        f"{f.poles[0] or '—'}",
                        f"{f.poles[1]}",
                    )
                ),
            ]
        )
        for ref in dict.fromkeys(p["reference"] for p in side["proofs"]):
            obj = json.loads(ref)
            lines.append(
                i18n.text("Evidence · frames {0}–{1} · {2}").format(
                    f"{obj['anchors'][0][0]}",
                    f"{obj['anchors'][1][0]}",
                    f"{', '.join(obj['signals'])}",
                )
            )
    if "summary" in data:
        summary = data["summary"]
        lines.append(
            i18n.text("Changes observed · ")
            + (", ".join(summary["changed"]) or i18n.text("no auditable"))
        )
        if m := data.get("match"):
            lines.append(
                i18n.text(
                    "F07 reference · Frames {0} and {1} · rank {2} · distance {3} · {4} refusal"
                ).format(
                    f"{m['anchors'][0]}",
                    f"{m['anchors'][1]}",
                    f"{m['rank']}",
                    f"{m['distance']:.5f}",
                    f"{data['refused']}",
                )
            )
        elif c["rule"] in v.STOP_RULES:
            lines.append(
                i18n.text("Independent representative stops · no common reference")
            )
        if common := data.get("common"):
            lo, hi = common["band"]
            bins = ", ".join(f"{10 * k}–{10 * k + 10}" for k in common["gas"])
            lines.append(
                i18n.text("Common throttle (%) · {0} · gyro {1}–{2} Hz").format(
                    f"{bins}", f"{lo:g}", f"{hi:g}"
                )
            )
            lines.append(
                i18n.text("Windows retained/excluded ")
                + " · ".join(
                    f"{name} {x} / {y}"
                    for name, (x, y) in zip("AB", common["windows"], strict=True)
                )
            )
        else:
            lines.append(data["refusal"])
        lines.extend(summary["blocks"])
    return "\n".join(lines)


class ChecksDialog(QDialog):
    def __init__(self, parent, cache, flights, active=0, axis=0, rule="pid.stop"):
        super().__init__(parent)
        self.setWindowTitle(i18n.text("Before/after verifications · Tuning Advisor"))
        self.resize(1060, 760)
        self.cache = cache
        self.flights = {f.key: f for f in flights}
        self.job = None
        self.record = None
        self.target = None
        layout = QVBoxLayout(self)
        self.body = QWidget()
        layout.addWidget(self.body, 1)
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)

        def row():
            r = QHBoxLayout()
            body.addLayout(r)
            return r

        line = row()
        self.history = combo(line, i18n.text("Record"))
        self.revisions = combo(line, i18n.text("Review"))
        self.archive = button(line, i18n.text("Archive"), self.toggle)
        self.new = button(
            line,
            i18n.text("New form"),
            lambda: self.history.setCurrentIndex(0),
        )
        self.form = QWidget()
        body.addWidget(self.form)
        form = QVBoxLayout(self.form)
        form.setContentsMargins(0, 0, 0, 0)
        form.addWidget(
            QLabel(
                i18n.text(
                    "New reference · Free Acro throughout the session, regardless of the comparison ranges."
                )
            )
        )
        top = QHBoxLayout()
        form.addLayout(top)
        self.source = combo(top, i18n.text("Flight A"))
        for f in flights:
            self.source.addItem(title(f), f.key)
        self.source.setCurrentIndex(active)
        self.rule = combo(top, i18n.text("Check"))
        for rid, name in RULE_NAMES.items():
            self.rule.addItem(name, rid)
        for rid in v.GAIN_RULES:
            self.rule.addItem(i18n.text("Qualified range · ") + rid[5:], rid)
        self.rule.setCurrentIndex(self.rule.findData(rule))
        self.axis = combo(top, i18n.text("Axis"))
        for name in AXES:
            self.axis.addItem(NAMES[name], name)
        self.axis.setCurrentIndex(axis)
        opts = QHBoxLayout()
        form.addLayout(opts)
        self.parameter = combo(opts, i18n.text("Setting"))
        self.direction = combo(opts, i18n.text("Target expected"))
        self.objective = combo(opts, i18n.text("Objective yaw"))
        for text, code in (
            (i18n.text("Not specified"), None),
            (i18n.text("Keep"), "preserve"),
            (i18n.text("Progressive"), "progressive"),
            (i18n.text("Reagent"), "responsive"),
        ):
            self.objective.addItem(text, code)
        self.note = QLineEdit()
        self.note.setPlaceholderText(
            i18n.text("Pilot note · planned modification, separate from readings")
        )
        self.note.setMaxLength(1000)
        form.addWidget(self.note)
        self.freeze = button(form, i18n.text("Freeze reference A"), self.prepare)
        self.freeze.setEnabled(bool(flights))
        self.rule.currentIndexChanged.connect(self.criteria)
        self.axis.currentIndexChanged.connect(self.criteria)
        self.actions = QWidget()
        body.addWidget(self.actions)
        actions = QHBoxLayout(self.actions)
        actions.setContentsMargins(0, 0, 0, 0)
        self.refresh_a = button(actions, i18n.text("Re-evaluate A"), self.reevaluate)
        self.other = combo(actions, i18n.text("Next flight B"))
        self.evaluate = button(actions, i18n.text("Assess B"), self.compare)
        self.config = button(actions, i18n.text("Fixed settings..."), self.settings)
        links = row()
        self.proofs = combo(links, i18n.text("Evidence"))
        self.jump = button(links, i18n.text("Open in Curves"), self.open_proof)
        self.outcome = label()
        body.addWidget(self.outcome)
        self.grid = table(
            [
                i18n.text("Role"),
                i18n.text("Indicator"),
                i18n.text("Expected direction"),
                "A",
                "B",
                "B − A",
                i18n.text("Unit"),
                i18n.text("Playback"),
            ]
        )
        self.grid.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Interactive
        )
        self.grid.setColumnWidth(1, 235)
        body.addWidget(self.grid, 2)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        body.addWidget(self.details, 3)
        self.status = label()
        layout.addWidget(self.status)
        self.history.currentIndexChanged.connect(self.select)
        self.revisions.currentIndexChanged.connect(self.display)
        self.criteria()
        self.reload()

    def criteria(self):
        r = v.RULE[self.rule.currentData()]
        yaw = r.rule_id == "yaw.feel"
        if yaw:
            self.axis.setCurrentIndex(2)
        self.axis.setEnabled(not yaw)
        self.objective.setEnabled(yaw)
        self.parameter.clear()
        for key in r.parameters:
            self.parameter.addItem(key.format(axis=self.axis.currentData()))
        self.direction.setEnabled(r.rule_id not in v.GAIN_RULES)
        self.direction.clear()
        for sign, text in (
            (-1, i18n.text("Decrease")),
            (1, i18n.text("Increase")),
        ):
            self.direction.addItem(text + " · " + METRIC[r.target_metric], sign)
        self.direction.setCurrentIndex(int(r.target_metric in v.HIGHER))
        if self.record is None:
            self.details.setPlainText(
                "\n".join(
                    [
                        r.check,
                        r.required,
                        r.tradeoff,
                        i18n.text("To be monitored · ")
                        + METRIC[r.guard_metric]
                        + i18n.text(
                            " and noise and tracking measures on common classes."
                        ),
                    ]
                )
            )

    def reload(self, uid=None):
        self.items = checks.records(self.cache)
        self.history.blockSignals(True)
        self.history.clear()
        self.history.addItem(i18n.text("New reference..."))
        seen = set()
        for item in self.items:
            if item.uid in seen:
                continue
            seen.add(item.uid)
            c = item.data["criteria"]
            name = item.data["a"]["log"]["file"]
            self.history.addItem(
                (i18n.text("Archived · ") if item.archived else "")
                + f"{name} · {c['parameter']} · {item.uid[:8]}",
                item.uid,
            )
        self.history.setCurrentIndex(max(0, self.history.findData(uid)) if uid else 0)
        self.history.blockSignals(False)
        self.select()

    def select(self):
        self.revisions.blockSignals(True)
        self.revisions.clear()
        self.versions = [r for r in self.items if r.uid == self.history.currentData()]
        for r in self.versions:
            self.revisions.addItem(
                f"r{r.revision} · {r.created} UTC · "
                + (
                    i18n.text("archived")
                    if r.archived
                    else "A/B"
                    if "b" in r.data
                    else "A"
                )
            )
        self.revisions.blockSignals(False)
        self.display()

    def display(self):
        index = self.revisions.currentIndex()
        self.record = item = self.versions[index] if index >= 0 else None
        self.form.setVisible(not item)
        self.actions.setVisible(bool(item))
        self.archive.setEnabled(index == 0)
        self.archive.setText(
            i18n.text("Reopen") if item and item.archived else i18n.text("Archive")
        )
        self.grid.setRowCount(0)
        self.other.clear()
        self.proofs.clear()
        self.jump.setVisible(bool(item))
        self.proofs.setEnabled(bool(item))
        self.jump.setEnabled(False)
        self.new.setEnabled(bool(item))
        if not item:
            self.note.clear()
            self.outcome.setText(
                i18n.text("The selection of B becomes available after recording of A.")
            )
            self.status.setText(
                i18n.text("Open flights to create a record.")
                if not self.flights
                else ""
            )
            self.criteria()
            return
        d = item.data
        c = d["criteria"]
        self.details.setPlainText(describe(d))
        self.config.setEnabled("b" in d)
        active = index == 0 and not item.archived
        a = self.flights.get(tuple(d["a"]["key"]))
        self.refresh_a.setEnabled(active and bool(a) and c["rule"] in v.RULE)
        stale = []
        missing = []
        for k in ("a", "b"):
            if k not in d:
                continue
            f = self.flights.get(tuple(d[k]["key"]))
            if not f:
                missing.append(k.upper())
            else:
                for proof in d[k]["proofs"]:
                    key = proof["key"]
                    self.proofs.addItem(
                        f"{k.upper()} · {title(f)} · {METRIC.get(key, key)}",
                        (f.key, proof["reference"]),
                    )
                try:
                    if v.signature(self.cache, f) != d[k]["signature"]:
                        stale.append(k.upper())
                except ERRORS:
                    stale.append(k.upper())
        self.jump.setEnabled(bool(self.proofs.count()))
        rule = v.RULE.get(c["rule"])
        if not rule or d["version"] != v.version(rule):
            stale.append(i18n.text("rule"))
        self.status.setText(
            " · ".join(
                [
                    *([i18n.text("Obsolete · ") + ", ".join(stale)] if stale else []),
                    *(
                        [i18n.text("Sources not open · ") + ", ".join(missing)]
                        if missing
                        else []
                    ),
                    i18n.text("Read-only history")
                    if not active
                    else i18n.text("A reassessment adds a revision."),
                ]
            )
        )
        if active and a and "A" not in stale and i18n.text("rule") not in stale:
            for f in self.flights.values():
                if f.key != a.key:
                    self.other.addItem(title(f), f.key)
                    if list(f.key) == d.get("b", {}).get("key"):
                        self.other.setCurrentIndex(self.other.count() - 1)
        self.evaluate.setEnabled(bool(self.other.count()))
        summary = d.get("summary")
        if summary:
            rows = summary["rows"]
            values = summary["observed"]
            observed = f"{c['parameter']} · " + (
                f"{values[0]} → {values[1]}"
                if values
                else i18n.text("Not comparable", context="checks")
            )
            self.outcome.setText(
                (
                    i18n.text(
                        "Trade-off · The target improved while the secondary metric worsened. "
                    )
                    if summary["tradeoff"]
                    else ""
                )
                + observed
                + i18n.text(" · Indeterminate attribution. ")
                + " · ".join(summary["blocks"])
            )
        else:
            self.outcome.setText(
                i18n.text(
                    "Frozen · select another open flight to evaluate the modification."
                )
            )
            rows = [
                v.indicator(
                    p["key"],
                    p["unit"],
                    p["value"],
                    None,
                    v.expected(c, p["key"]),
                )
                for p in d["a"]["proofs"]
            ]

        def number(x):
            return "—" if x is None else f"{x:.6g}"

        fill(
            self.grid,
            [
                [
                    i18n.text("Target")
                    if r["key"] == c["target"]
                    else i18n.text("Tracking")
                    if r["direction"] or r["key"] == c["guard"]
                    else i18n.text("Background"),
                    METRIC.get(r["key"], r["key"]),
                    {
                        -1: i18n.text("Decrease"),
                        0: "—",
                        1: i18n.text("Increase"),
                    }[r["direction"]],
                    number(r["a"]),
                    number(r["b"]),
                    signed(r["delta"]),
                    r["unit"],
                    r["state"],
                ]
                for r in rows
            ],
        )

    def open_proof(self):
        self.target = self.proofs.currentData()
        self.accept()

    def settings(self):
        flights = [v.frozen_flight(self.record.data[k]) for k in ("a", "b")]
        dialog = ConfigurationDialog(self, flights, flights[0])
        dialog.exec()
        dialog.deleteLater()

    def toggle(self):
        try:
            item = self.record
            self.reload(
                checks.save(self.cache, item.data, item, archived=not item.archived)
            )
        except ERRORS as exc:
            self.status.setText(str(exc))

    def prepare(self):
        args = (
            self.flights[self.source.currentData()],
            self.rule.currentData(),
            self.axis.currentData(),
            self.parameter.currentText(),
            self.direction.currentData(),
            self.note.text(),
            self.objective.currentData() if self.objective.isEnabled() else None,
        )
        self.start(v.freeze, args)

    def reevaluate(self):
        d = self.record.data
        c = d["criteria"]
        self.start(
            v.freeze,
            (
                self.flights[tuple(d["a"]["key"])],
                c["rule"],
                c["axis"],
                c["parameter"],
                c["direction"],
                c["note"],
                c["objective"],
            ),
        )

    def compare(self):
        d = self.record.data
        self.start(
            v.evaluate,
            (
                d,
                self.flights[tuple(d["a"]["key"])],
                self.flights[self.other.currentData()],
            ),
        )

    def start(self, func, args):
        self.body.setEnabled(False)
        self.status.setText(i18n.text("Analysis of the evidence in progress..."))
        self.job = Job(func, (self.cache, *args), self.record)
        self.job.finished.connect(self.complete)
        self.job.start()

    def complete(self):
        job = self.job
        if not job:
            return
        self.job = None
        self.body.setEnabled(True)
        job.deleteLater()
        if not job.result:
            prefix, sep, code = job.error.partition(" · ")
            self.status.setText(
                prefix + sep + reason(code)
                if sep
                else job.error or i18n.text("Calculation interrupted")
            )
            return
        try:
            uid = checks.save(self.cache, job.result, job.previous)
            self.reload(uid)
        except ERRORS as exc:
            self.status.setText(str(exc))

    def done(self, result):
        if self.job:
            self.job.requestInterruption()
            self.job.wait()
            self.job.deleteLater()
            self.job = None
        super().done(result)


def open_checks(parent, cache, sessions, active=None, axis=0, rule="pid.stop"):
    from PySide6.QtWidgets import QMessageBox

    try:
        flights = live_flights(cache, [s for s in sessions if s.get("frames")])
        index = next((i for i, f in enumerate(flights) if f.key == active), 0)
        d = ChecksDialog(parent, cache, flights, index, axis, rule)
        d.exec()
        d.deleteLater()
        return d.target
    except ERRORS as exc:
        QMessageBox.warning(parent, i18n.text("Records unavailable"), str(exc))
