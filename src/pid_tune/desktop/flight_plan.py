"""Offline flight preparation from the selected setting or comparison."""

from dataclasses import dataclass

from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..blackbox.settings import AXES
from .advisor import RULE_NAMES, simulator_notice
from .events import NAMES
from .gains import GUIDE
from .health import card
from .navigation import caption
from .welcome import paragraph


@dataclass(frozen=True)
class Plan:
    source: str
    decision: str
    before: str
    during: str
    after: str
    rule: str | None

    @property
    def steps(self):
        return (
            (i18n.text("Before the flight"), self.before),
            (i18n.text("During flight"), self.during),
            (i18n.text("On return"), self.after),
        )

    def text(self):
        return "\n\n".join(
            (
                i18n.text("PID Tune · Next flight"),
                self.source,
                self.decision,
                *(f"{title}\n{body}" for title, body in self.steps),
            )
        )


def source_label(session, axis):
    return (
        f"{session['file']} · {i18n.text('Session')} {session['index']} · {NAMES[axis]}"
    )


def gestures(axis, group=0, key="D"):
    if group == 1:
        action = i18n.text(
            "Find the same throttle ranges and motor speeds. Keep the gyro tracks and motor speeds in the log if available."
        )
    elif key in ("tpa", "low_tpa", "gravity", "relax"):
        action = i18n.text(
            "Reproduce the usual throttle variations under similar conditions. Note the passages where the behaviour changes."
        )
    elif key in ("idle", "motor_output_limit"):
        action = i18n.text(
            "Find several usual low throttle crossings. Keep the motor speed measurements if available."
        )
    elif key in ("Feedforward", "rates", "radio"):
        action = i18n.text(
            "Repeat similar stick movements in {0}. Note the feeling at the beginning of the movement."
        ).format(f"{NAMES[axis].lower()}")
    elif key == "I":
        action = i18n.text(
            "Identify the stable control phases and any drifts on this axis."
        )
    else:
        action = i18n.text(
            "Record several {0} stops at similar rotation rates and throttle levels."
        ).format(f"{NAMES[axis].lower()}")
    return i18n.text("Use the same drone under similar conditions. ") + action


def setting_plan(session, axis, group, row, check):
    source = i18n.text("{0}\n{1} · Value of the log {2}").format(
        f"{source_label(session, axis)}", f"{row.label}", f"{row.current}"
    )
    rule = check.partition("/")[0] if check else None
    if notice := simulator_notice(session):
        source += "\n" + notice
    if row.exploratory:
        decision = i18n.text(
            "Low confidence · {0} · {1} → {2}. Hypothesis not validated."
        ).format(f"{row.label}", f"{row.current}", f"{row.target}")
        before = (
            row.why
            + " "
            + row.tip
            + i18n.text(
                " Resolve warnings before testing. Save the profile and change only one parameter."
            )
        )
        after = i18n.text(
            "Compare the two logs with Ctrl+O. Return to {0} if oscillations, noise or tracking deteriorate."
        ).format(f"{row.current}")
        return Plan(
            source, decision, before, gestures(axis, group, row.key), after, rule
        )
    if row.target != "—":
        decision = i18n.text("Proposed test {0} · {1}").format(
            f"{row.label}", f"{row.target}"
        )
        before = row.why + i18n.text(
            " Note the initial value. Only change this setting."
        )
        if group == 0:
            rule = "gain." + row.key
    else:
        decision = i18n.text("Keep current settings.")
        before = row.why + i18n.text(
            " No numeric target has been validated for this setting."
        )
    tip = GUIDE.get(row.key, row.tip) if group == 0 else row.tip
    after = i18n.text("Import both logs with Ctrl+O. ") + tip
    return Plan(source, decision, before, gestures(axis, group, row.key), after, rule)


def comparison_plan(session, axis, result, other=None, changes=0):
    source = i18n.text("Reference A · ") + source_label(session, axis)
    before = i18n.text("Keep log A and record the conditions of the reference flight.")
    after = i18n.text(
        "Import A and the new log with Ctrl+O. Compare stops on the same axis."
    )
    if result and other:
        source += i18n.text("\nTrial B · ") + source_label(other, axis)
        pairs = i18n.counted(result.count, "pair", "pairs")
        before = i18n.text("Compared {0} {1} of stops. ").format(
            f"{result.count}", f"{pairs}"
        )
        before += (
            i18n.text(
                "Several settings have changed. Check the deviations before interpreting the result."
            )
            if changes > 1
            else i18n.text(
                "Check the configuration and conditions of the flight to be repeated."
            )
        )
        x, y = result.metrics[3]
        if x is not None and y is not None and y > x:
            after += i18n.text(" Check to see if the D-term noise increase repeats.")
        else:
            after += i18n.text(
                " Also check the tracking error and the noise of the D term."
            )
    return Plan(
        source,
        i18n.text("Repeat the flight without further change.")
        if result
        else i18n.text("Keep current settings to establish a reference."),
        before,
        gestures(axis),
        after,
        "pid.stop",
    )


class FlightPlan(QDialog):
    OPEN_CHECKS = 2

    def __init__(self, host, plan, *, comparison=False, title=None):
        super().__init__(host)
        self.plan = plan
        self.setWindowTitle(
            title
            or (
                i18n.text("Plan a follow-up flight")
                if comparison
                else i18n.text("Prepare next flight")
            )
        )
        self.resize(670, min(635, host.height() - 45))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 18, 22, 18)
        outer.setSpacing(12)
        outer.addWidget(caption(self.windowTitle(), "title"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll, 1)
        body = QWidget()
        scroll.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(12)
        layout.addWidget(paragraph(plan.source))
        decision = paragraph(plan.decision)
        decision.setStyleSheet(
            "background:#192941; border:1px solid #2c486e; border-radius:10px; padding:13px; color:#e4edfa; font-weight:600;"
        )
        layout.addWidget(decision)
        for i, (heading, description) in enumerate(plan.steps, 1):
            step = card(layout, f"{i}   {heading}", 0)
            step.setContentsMargins(16, 12, 16, 12)
            step.addWidget(paragraph(description))
        layout.addStretch()
        if plan.rule:
            name = RULE_NAMES.get(plan.rule, plan.rule.removeprefix("gain."))
            self.checks = QPushButton(
                i18n.text("Open records · {0} →").format(f"{name}")
            )
            self.checks.setObjectName("primary" if comparison else "learn")
            self.checks.clicked.connect(lambda: self.done(self.OPEN_CHECKS))
            outer.addWidget(self.checks)
        actions = QHBoxLayout()
        outer.addLayout(actions)
        self.copy = QPushButton(i18n.text("Copy Plan"))
        self.copy.clicked.connect(self.copy_plan)
        actions.addWidget(self.copy)
        actions.addStretch()
        close = QPushButton(i18n.text("Close"))
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        if not comparison:
            self.compare = QPushButton(i18n.text("Use this flight as A →"))
            self.compare.setObjectName("primary")
            self.compare.clicked.connect(self.accept)
            actions.addWidget(self.compare)

    def copy_plan(self):
        QApplication.clipboard().setText(self.plan.text())
        self.copy.setText(i18n.text("Plan copied ✓"))


def show_plan(host, session, axis, plan, *, comparison=False):
    dialog = FlightPlan(host, plan, comparison=comparison)
    result = dialog.exec()
    dialog.deleteLater()
    if result == FlightPlan.OPEN_CHECKS and plan.rule:
        host.open_checks(session=session, axis=AXES.index(axis), rule=plan.rule)
    elif result == QDialog.DialogCode.Accepted and not comparison:
        host.before_after.from_settings(use_active=True)


def calibration_plan(book, scope, value, minimum, step, metric=None):
    """Describe only the observed B and the collection protocol, never a new target."""
    log = book.reference.log
    source = i18n.text("Reference · {0} · Session {1}\n{2}").format(
        f"{log['file']}", f"{log['index']}", f"{scope}"
    )
    if value is not None:
        unit = " Hz" if book.key.endswith("_static_hz") else ""
        source += i18n.text(" · B observed {0}{1}").format(f"{value}", f"{unit}")
    if step.alert or step.action == "influence":
        if step.alert:
            reason = (
                i18n.text("Degradation observed")
                if step.action == "inspect"
                else i18n.text("Degradation revealed by withdrawal of a pair")
            )
            reason += f" · {NAMES[step.alert.axis]} · {metric}."
        else:
            reason = i18n.text("The verdict depends on a pair of flights.")
        return Plan(
            source,
            i18n.text("Suspend testing of B. Check the summary before proceeding."),
            reason
            + i18n.text(
                " Compare the equipment, configurations and conditions of the flights concerned."
            ),
            i18n.text("No new tests of B to be planned on the basis of this summary."),
            i18n.text(
                "In the summary, examine the deviations by measure and the influence of the flights. Keep the unfavourable pairs."
            ),
            None,
        )
    if step.action == "complete":
        return Plan(
            source,
            i18n.text("Collection completed for this value. No automatic target."),
            i18n.text(
                "The three steps each have at least two pairs. Keep the current settings."
            ),
            i18n.text("No additional flights required for this check."),
            i18n.text(
                "Reread the measurements and the differences between flights. A stable verdict does not alone demonstrate a benefit."
            ),
            None,
        )
    stage = {
        "repeat": i18n.text("Repetition A/A"),
        "calibration": i18n.text("Calibration A/B"),
        "validation": i18n.text("Validation A/B"),
    }[step.action]
    protocol = (
        i18n.text("Two flights at the reference settings.")
        if step.action == "repeat"
        else i18n.text(
            "Use the reference settings for A. Change only the selected parameter for B."
        )
    )
    if step.action != "repeat":
        protocol += i18n.text(" Use existing logs") + (
            i18n.text(" with the same B value as observed.")
            if value is not None
            else i18n.text(" with an isolated change.")
        )
    a, b, c = step.missing
    scope_axes = (
        i18n.text("on each of the three axes")
        if len(book.axes) == 3
        else (i18n.text("in {0}").format(f"{NAMES[book.axes[0]].lower()}"))
    )
    return Plan(
        source,
        (
            i18n.text(
                "{0} · Choose two different files, excluding the reference and earlier trials. This summary does not require any change."
            ).format(f"{stage}")
        ),
        protocol
        + (
            i18n.text(
                " To reach two pairs per step, collect {0} files from separate flights.\nMissing pairs · A/A {1} · Calibration {2} · Validation {3}"
            ).format(f"{2 * sum(step.missing)}", f"{a}", f"{b}", f"{c}")
        ),
        (
            i18n.text(
                "Find at least {0} {1} {2} at similar rotation rates and throttle levels. Keep the same equipment and similar conditions."
            ).format(
                f"{minimum}",
                i18n.counted(minimum, "matched stop", "matched stops"),
                f"{scope_axes}",
            )
        ),
        (
            i18n.text(
                "With Ctrl+O, open the reference and both files of the same profile. Select the reference session then Settings → Personal Calibration → {0}."
            ).format(f"{stage}")
        ),
        None,
    )
