"""Read-only links from exploratory measurements to existing Advisor decisions."""

from dataclasses import dataclass

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton

from pid_tune import i18n

from .before_after import number
from .navigation import caption
from .setting_rows import GAINS, advanced, filters, gains


@dataclass(frozen=True)
class Evidence:
    axis: str
    summary: str
    follow_up: str
    settings: tuple[tuple[int, str], ...]


def throttle_evidence(axis, episode, title):
    if episode.status not in ("transient", "persistent", "background"):
        return None
    summary = i18n.text(
        "Propwash · {0} s · {1} · Gyro 20–90 Hz of {2} to {3} (°/s)²."
    ).format(
        f"{number(episode.seconds)}",
        f"{title}",
        f"{number(episode.gyro[0])}",
        f"{number(episode.gyro[1])}",
    )
    if episode.status == "transient":
        return Evidence(
            axis,
            summary,
            i18n.text(
                "Compare several throttle variations with a steady setpoint. Check D-term noise before any test. The cause remains uncertain."
            ),
            ((0, "D"), (1, "dterm_lpf1"), (2, "gravity")),
        )
    return Evidence(
        axis,
        summary,
        i18n.text(
            "Check propellers and fasteners, then compare peaks to constant throttle motor speeds. This measure does not determine any cutoff."
        ),
        ((1, "rpm"), (1, "gyro_lpf2"), (1, "dyn_notch")),
    )


def direction_evidence(axis, data):
    if not data.result:
        return None
    count = data.result.count
    diff = data.differences()[0]
    summary = i18n.text(
        "Asymmetries · {0} {1} · Median rebound gap (positive minus negative direction) of {2} points."
    ).format(
        f"{count}",
        i18n.counted(count, "pair", "pairs"),
        f"{number(diff)}",
    )
    tip = i18n.text(
        "Repeat the stops in both directions and check the propellers and motors. An axis gain affects both directions."
    )
    if count < 5:
        tip = i18n.text("Few pairs available. ") + tip
    return Evidence(axis, summary, tip, ((0, "D"), (0, "P"), (2, "motor_output_limit")))


def trend_evidence(axis, setting, paired, active):
    stats = paired[active]
    if not stats.count:
        return None
    others = [s.metrics[0] for k, s in paired.items() if k != active]
    reference = (
        (i18n.text("{0} % on the other flight").format(f"{number(others[0])}"))
        if len(others) == 1
        else (
            i18n.text("of {0} to {1} % on other flights").format(
                f"{number(min(others))}", f"{number(max(others))}"
            )
        )
    )
    gestures = (
        i18n.text("1 common maneuver")
        if stats.count == 1
        else (i18n.text("{0} common maneuvers").format(f"{stats.count}"))
    )
    summary = i18n.text(
        "Trends · {0} flights · {1} per flight · Median rebound of active flight {2} %, {3}."
    ).format(
        f"{len(paired)}", f"{gestures}", f"{number(stats.metrics[0])}", f"{reference}"
    )
    tip = i18n.text(
        "Check the other configuration differences and compare the tracking to D-term noise before attributing any change to this setting."
    )
    if stats.metrics[3] is None:
        tip = i18n.text(
            "Incomplete D-term noise. Check the presence of the D term in logs before comparing damping."
        )
    if stats.count < 5:
        tip = i18n.text("Few common maneuvers. ") + tip
    return Evidence(axis, summary, tip, (setting,))


class AdviceBar(QHBoxLayout):
    def __init__(self, dialog, host, session):
        super().__init__()
        self.host = host
        self.session = session
        self.generation = host.dashboard.generation
        self.evidence = None
        self.label = caption(i18n.text("Tuning Advisor"), "step")
        self.picker = QComboBox()
        self.picker.setAccessibleName(
            i18n.text("Adjustment to be examined on active flight")
        )
        self.picker.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.open = QPushButton(i18n.text("See setting →"))
        self.open.setObjectName("primary")
        self.open.clicked.connect(dialog.accept)
        self.addWidget(self.label)
        self.addWidget(self.picker, 1)
        self.addWidget(self.open)
        self.addWidget(dialog.close_button)
        self.update_evidence(None)
        host.dashboard.updated.connect(self.refresh)

    def valid(self):
        return (
            self.host.explorer.session is self.session
            and self.host.dashboard.generation == self.generation
        )

    def update_evidence(self, evidence):
        self.evidence = evidence
        self.refresh()

    def refresh(self):
        e = self.evidence
        available = e is not None and self.valid()
        for widget in (self.label, self.picker, self.open):
            widget.setVisible(available)
        self.open.setEnabled(available)
        if not available:
            return
        plan = self.host.dashboard.results.get("advisor", ({},))[0].get("plan", {})
        selected = self.picker.currentData()
        with QSignalBlocker(self.picker):
            self.picker.clear()
            for group, key in e.settings:
                build = (gains, filters, advanced)[group]
                row = next(r for r in build(self.session, plan, e.axis) if r.key == key)
                decision = (
                    row.decision
                    if row.target == "—"
                    else f"{row.decision} · {row.target}"
                )
                label = f"{row.label} · {GAINS[key][0]}" if group == 0 else row.label
                self.picker.addItem(
                    f"{label}   ·   {row.current}   ·   {decision}", key
                )
                self.picker.setItemData(
                    self.picker.count() - 1, row.why, Qt.ItemDataRole.ToolTipRole
                )
            if (index := self.picker.findData(selected)) >= 0:
                self.picker.setCurrentIndex(index)

    def selection(self):
        if self.valid() and self.evidence and self.picker.currentIndex() >= 0:
            return self.evidence, self.evidence.settings[self.picker.currentIndex()]
