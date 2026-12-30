"""Static stage sensitivity and measured motor/constant spectral tracks."""

from dataclasses import replace

import numpy as np
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..advisor.filters import DEFAULT_DELAY_MS, DEFAULT_LOSS_DB, envelope
from ..analysis.chain import chain
from ..blackbox.settings import AXES
from .effort import review_text
from .events import NAMES
from .maneuvers import table
from .response import label
from .robustness import trial_note
from .stop_response import fill

TEXT = {
    "unsupported_firmware": i18n.text("Unsupported firmware revision"),
    "invalid_clock": i18n.text("Invalid clock"),
    "no_free_flight": i18n.text("No free Acro segment"),
    "disabled": i18n.text("Off"),
    "unknown_rate": i18n.text("Unknown sample rate"),
    "dynamic": i18n.text("Dynamic cutoff"),
    "unsupported_stage": i18n.text("Unmodelled stage"),
    "no_spectrum": i18n.text("Missing spectrum"),
    "no_telemetry": i18n.text("Missing eRPM or pole count"),
    "no_throttle": i18n.text("Insufficient throttle classes"),
    "no_track": i18n.text("No track selected"),
    "in_band": i18n.text("In the range"),
    "outside_band": i18n.text("Outside range"),
    "unknown": i18n.text("Incomplete adjustment"),
    "uncovered_rank": i18n.text("Uncovered"),
    "fade": i18n.text("Progressive zone"),
    "above_max": i18n.text("Above the ceiling"),
    "below_min": i18n.text("Under minimum"),
    "configured_rank": i18n.text("Rang configured"),
}
LABELS = {
    "gyro_lpf1": "Gyro LPF 1",
    "gyro_lpf2": "Gyro LPF 2",
    "dterm_lpf1": "D LPF 1",
    "dterm_lpf2": "D LPF 2",
    "rpm": "RPM",
    "dyn_notch": "Dynamic Notch",
}


def filter_range(h):
    peaks = h["evidence"]["peaks"]
    note = i18n.text("Trial range {0}–{1} Hz across {2} peaks.").format(
        h["lower"], h["upper"], len(peaks)
    )
    if h["reason"] == "dynamic_max":
        note += " " + i18n.text(
            "Change only the maximum. Keep the minimum at {0} Hz. Simulation at the fixed ceiling, without throttle tracking."
        ).format(h["evidence"]["minimum_hz"])
    return note


def dynamic_note():
    return i18n.text(
        "A ceiling trial requires a repeated peak with at least 70% throttle throughout the measured window."
    )


def trial_text(h):
    return (
        i18n.text("Low confidence · {0} → {1} Hz ({2} Hz), peak at {3} Hz. ").format(
            h["current"],
            h["value"],
            f"{h['delta']:+d}",
            f"{h['evidence']['frequency_hz']:.0f}",
        )
        + filter_range(h)
        + " "
    )


class FilterPanel(QWidget):
    def __init__(self, advisor):
        super().__init__()
        self.advisor = advisor
        self.stages = {s.key: s for s in chain(advisor.session).stages}
        layout = QVBoxLayout(self)
        self.title = label()
        layout.addWidget(self.title)
        budgets = QHBoxLayout()
        layout.addLayout(budgets)

        def spin(title, value, unit):
            budgets.addWidget(QLabel(title))
            box = QDoubleSpinBox()
            box.setAccessibleName(title)
            box.setSuffix(unit)
            box.setValue(value)
            box.setSingleStep(value / 2)
            box.valueChanged.connect(self.recalculate)
            budgets.addWidget(box)
            return box

        self.delay = spin(
            i18n.text("Additional delay at 0 Hz"),
            DEFAULT_DELAY_MS,
            " ms",
        )
        self.loss = spin(
            i18n.text("Maximum loss of attenuation"),
            DEFAULT_LOSS_DB,
            " dB",
        )
        self.objective = QComboBox()
        self.objective.setAccessibleName(i18n.text("Simulation objective"))
        self.objective.addItems(
            [
                i18n.text("Explore both directions"),
                i18n.text("Reduce the selected peak of"),
                i18n.text("Reduce the delay to 0 Hz of"),
            ]
        )
        budgets.addWidget(self.objective)
        self.amount = QDoubleSpinBox()
        self.amount.setAccessibleName(i18n.text("Simulated minimum effect"))
        self.amount.setDecimals(3)
        self.amount.setMinimum(0.001)
        self.amount.hide()
        self.amount.valueChanged.connect(self.recalculate)
        self.objective.currentIndexChanged.connect(self.change_goal)
        budgets.addWidget(self.amount)
        self.grid = table(
            [
                i18n.text("Stage"),
                i18n.text("Type"),
                i18n.text("Sample rate"),
                i18n.text("Current"),
                i18n.text("Simulated range"),
                i18n.text("Difference in Hz"),
                i18n.text("Entry"),
            ]
        )
        self.grid.currentCellChanged.connect(self.choose)
        layout.addWidget(self.grid, 2)
        variant = QHBoxLayout()
        layout.addLayout(variant)
        self.detail = label()
        variant.addWidget(self.detail, 1)
        self.cutoff = QSpinBox()
        self.cutoff.setAccessibleName(i18n.text("Cutoff to simulate"))
        self.cutoff.setSuffix(" Hz")
        self.cutoff.valueChanged.connect(self.preview)
        variant.addWidget(self.cutoff)
        self.trial = QPushButton(i18n.text("Simulate variant..."))
        self.trial.clicked.connect(self.open_trial)
        variant.addWidget(self.trial)
        layout.addWidget(
            QLabel(i18n.text("Persistent paths · comparison with recorded setting"))
        )
        self.tracks = table(
            [
                i18n.text("Filter"),
                i18n.text("Axis"),
                i18n.text("Setting"),
                i18n.text("Suggestion"),
                i18n.text("Peak in Hz"),
                i18n.text("Classes"),
                i18n.text("Verification"),
            ]
        )
        self.tracks.currentCellChanged.connect(self.track_changed)
        layout.addWidget(self.tracks, 3)
        bottom = QHBoxLayout()
        layout.addLayout(bottom)
        self.info = label()
        bottom.addWidget(self.info, 1)
        self.jump = QPushButton(i18n.text("See the frames"))
        self.jump.clicked.connect(
            lambda: advisor.jump(self.peaks[self.tracks.currentRow()]["reference"])
        )
        bottom.addWidget(self.jump)
        self.clear()

    def clear(self, message=""):
        self.rows = []
        self.peaks = []
        self.grid.setRowCount(0)
        self.tracks.setRowCount(0)
        self.choose(-1)
        self.info.clear()
        self.title.setText(message)

    def present(self, report, axis):
        self.clear()
        data = report["plan"]["filters"]
        if data["reason"]:
            self.title.setText(TEXT[data["reason"]])
            return
        self.title.setText(
            i18n.text(
                "Simulation of insulated stages · Modifiable test limits, common to all three axes. These ranges are not validated in flight."
            )
        )
        self.context = report["context"]
        self.replay_plan = report["plan"]
        self.effort = report["plan"].get("effort", {})
        self.axes = []
        self.rows = data["stages"]
        lines = []
        for r in data["notches"]:
            if axis and r["axis"] != axis:
                continue
            for p in r["peaks"] or [None]:
                self.axes.append(r["axis"])
                self.peaks.append(p)
                lines.append(
                    [
                        LABELS[r["stage"]],
                        NAMES[r["axis"]],
                        r["setting"],
                        (p["rule"].upper() if p["motor"] else i18n.text("Fixed"))
                        if p
                        else "—",
                        f"{p['frequency_hz']:.1f}" if p else "—",
                        f"{p['classes']}/{p['eligible']}" if p else "—",
                        TEXT[p["coverage"] if p else r["reason"]],
                    ]
                )
        fill(self.tracks, lines)
        self.tracks.selectRow(next((i for i, p in enumerate(self.peaks) if p), 0))

    def change_goal(self, index):
        self.amount.setVisible(index != 0)
        self.amount.setSuffix(" dB" if index == 1 else " ms")
        self.amount.setSingleStep(0.1 if index == 1 else 0.01)
        self.amount.setValue(0.5 if index == 1 else 0.01)
        self.recalculate()

    def track_changed(self, index, *_):
        if index < 0:
            return
        previous = getattr(self, "axis", None)
        self.axis = self.axes[index]
        self.reference = self.context.get(self.axis, {}).get("trial_reference")
        if (
            self.objective.currentIndex() == 1
            or self.grid.rowCount() == 0
            or previous != self.axis
        ):
            self.recalculate()
        self.preview()

    def visible_hint(self, row):
        # The Advisor used the default noise objective, not a custom F20 request.
        h = row.get("hypothesis")
        if (
            h
            and not self.objective.currentIndex()
            and h["evidence"]["delay_ms"] <= self.delay.value() + 1e-12
        ):
            return h
        return None

    def recalculate(self):
        if not self.rows:
            return
        selected = self.grid.currentRow()
        self.ranges = []
        lines = []
        for r in self.rows:
            s = self.stages[r["stage"]]
            entry = [
                LABELS[s.key],
                s.kind,
                f"{s.rate:g} Hz" if s.rate else "—",
                s.setting,
            ]
            sim = None
            if r["simulation"]:
                goal = self.objective.currentIndex()
                options = {}
                if goal == 1:
                    i = self.tracks.currentRow()
                    peak = self.peaks[i] if i >= 0 else None
                    if not peak or peak["frequency_hz"] >= s.rate / 2:
                        lines.append(
                            [
                                *entry,
                                i18n.text("Peak unavailable"),
                                "—",
                                "—",
                            ]
                        )
                        self.ranges.append(None)
                        continue
                    options = {
                        "reduction_db": self.amount.value(),
                        "peak_hz": peak["frequency_hz"],
                    }
                elif goal == 2:
                    options = {"advance_ms": self.amount.value()}
                sim = envelope(s, self.delay.value(), self.loss.value(), **options)
                if sim is None:
                    lines.append([*entry, i18n.text("No notch"), "—", "—"])
                    self.ranges.append(None)
                    continue
                entry.extend(
                    [
                        f"{sim['lower']}–{sim['upper']} Hz",
                        (
                            i18n.text("{0} to {1}").format(
                                f"{sim['delta_lower']:+}", f"{sim['delta_upper']:+}"
                            )
                        ),
                        i18n.text("Theory alone")
                        if not self.reference or not r["replay"][self.axis]["field"]
                        else NAMES[self.axis],
                    ]
                )
            else:
                if h := self.visible_hint(r):
                    entry.extend(
                        [
                            f"max. {h['lower']}–{h['upper']} Hz",
                            f"{h['delta']:+d}",
                            i18n.text("Low confidence"),
                        ]
                    )
                else:
                    entry.extend([TEXT[r["reason"]], "—", "—"])
            lines.append(entry)
            self.ranges.append(sim)
        self.grid.setRowCount(0)
        fill(self.grid, lines)
        self.grid.selectRow(
            selected
            if selected >= 0
            else next((i for i, r in enumerate(self.ranges) if r), 0)
        )

    def choose(self, index, *_):
        self.stage = None
        self.detail.clear()
        self.detail.setToolTip("")
        sim = self.ranges[index] if index >= 0 else None
        self.cutoff.setEnabled(bool(sim))
        self.cutoff.setVisible(bool(sim))
        self.trial.setEnabled(bool(sim))
        if index >= 0 and self.rows[index]["reason"] == "dynamic":
            row = self.rows[index]
            if hint := self.visible_hint(row):
                self.detail.setText(trial_text(hint))
            elif row.get("hypothesis"):
                self.detail.setText(
                    i18n.text(
                        "Target inaccessible within selected limits or absent peak."
                    )
                )
            elif row.get("minimum"):
                self.detail.setText(dynamic_note())
        if not sim and index >= 0 and self.rows[index]["simulation"]:
            self.detail.setText(
                i18n.text("Target inaccessible within selected limits or absent peak.")
            )
        if sim:
            row = self.rows[index]
            self.stage = self.stages[row["stage"]]
            self.cutoff.setRange(sim["lower"], sim["upper"])
            self.cutoff.setValue(self.stage.cutoff)
            entry = row["replay"][self.axis]
            replay = entry["reason"] or entry["field"]
            if not self.reference:
                replay = i18n.text("No replay window on this axis")
            suggestion = ""
            if h := self.visible_hint(row):
                suggestion = trial_text(h)
            self.detail.setText(
                i18n.text("{0}{1} · {2} · Initial delay at 0 Hz {3} ms").format(
                    f"{suggestion}",
                    f"{NAMES[self.axis]}",
                    f"{replay}",
                    f"{sim['baseline_delay_ms']:.3f}",
                )
            )
        if (
            index >= 0
            and (hint := self.visible_hint(self.rows[index]))
            and (note := trial_note(self.replay_plan, hint["parameter"]))
        ):
            self.detail.setText(self.detail.text() + "\n" + note)
        if index >= 0 and (review := self.effort.get(self.axis)):
            self.detail.setText(self.detail.text() + "\n" + review_text(review))
            self.detail.setToolTip(review_text(review, details=True))
        self.preview()

    def preview(self, *_):
        index = self.tracks.currentRow()
        peak = self.peaks[index] if 0 <= index < len(self.peaks) else None
        self.jump.setEnabled(bool(peak))
        self.info.clear()
        if not peak:
            return
        text = peak["detail"] + " · " + peak["source"]
        stage = self.stage
        hz = peak["frequency_hz"]
        if stage and hz < stage.rate / 2:
            f = np.array([hz])
            b = replace(stage, cutoff=self.cutoff.value())
            delta = 20 * np.log10(abs(b.transfer(f)[0] / stage.transfer(f)[0]))
            text += i18n.text(
                " · Theoretical change in gain of {0} at this frequency {1} dB"
            ).format(f"{LABELS[stage.key]}", f"{delta:+.2f}")
        self.info.setText(text)

    def open_trial(self):
        from .trial import TrialDialog

        d = TrialDialog(self, self.advisor.session, self.stage, self.advisor.explorer)
        d.reference = self.reference or ""
        d.replay_label = i18n.text("Replay the longest Acro segment")
        d.run_button.setText(d.replay_label)
        d.run_button.setToolTip(
            i18n.text(
                "Only in active selection, over the longest continuous Acro interval."
            )
        )
        d.axis.setCurrentIndex(AXES.index(self.axis))
        d.cutoff.setValue(self.cutoff.value())
        peak = self.peaks[self.tracks.currentRow()]
        if peak and peak["frequency_hz"] < self.stage.rate / 2:
            center = round(peak["frequency_hz"])
            d.low.setValue(max(0, center - 20))
            d.high.setValue(min(d.high.maximum(), center + 20))
        d.refresh()
        d.exec()
        d.deleteLater()
