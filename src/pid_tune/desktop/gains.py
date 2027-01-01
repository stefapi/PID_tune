"""Show the same per-axis decisions as the offline JSON report."""

from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..advisor.gains import GUARDS, TARGET
from .effort import review_text
from .events import NAMES
from .evidence import LIMITS, METRICS
from .maneuvers import table
from .response import label
from .robustness import peak_summary, trial_note
from .stop_response import fill

REASONS = {
    "conflict": i18n.text("Conflict of settings"),
    "unsupported_firmware": i18n.text("Unsupported firmware"),
    "invalid_clock": i18n.text("Invalid clock"),
    "no_free_flight": i18n.text("No free Acro"),
    "unknown_gain": i18n.text("Unknown value"),
    "inactive": i18n.text("Zero value"),
    "blocked": i18n.text("Priority check"),
    "missing_term": i18n.text("Incomplete term or maneuver"),
    "missing_guard": i18n.text("Incomplete measures"),
    "no_calibration": i18n.text("Missing calibration"),
    "outside_domain": i18n.text("Range not confirmed"),
    "qualified": i18n.text("Validated in this context"),
}
METRIC_NAMES = {
    **METRICS,
    "margin_percent": i18n.text("Minimum motor margin at stops"),
}
GUIDE = {
    "P": i18n.text("Compare tracking error and rebounds on several similar stops."),
    "I": i18n.text(
        "Find repeated drift under steady stick input and inspect the I term."
    ),
    "D": i18n.text("Compare rebound, D-term power and motor headroom across stops."),
    "D Max": i18n.text(
        "Check whether dynamic D is active. The D peak alone cannot establish this."
    ),
    "Feedforward": i18n.text(
        "Compare F peaks and initial tracking error for similar setpoint changes."
    ),
}


def extension_note(row, h=None):
    if row.get("reason") not in (
        "blocked",
        "no_calibration",
        "missing_guard",
        "missing_term",
    ):
        return ""
    if row["gain"] == "D Max":
        if not h and (info := row.get("dynamic_d")):
            paths = {
                "gyro": i18n.text("Gyro"),
                "setpoint": i18n.text("Setpoint"),
                "both": i18n.text("Gyro") + " + " + i18n.text("Setpoint"),
            }
            path = paths.get(info["source"], i18n.text("Unknown"))
            return (
                path
                + " · "
                + i18n.text(
                    "TRYP · d_max_gain {0}, d_max_advance {1}. Stops with F and D peaks: {2}. Actual D Max activation is unconfirmed."
                ).format(
                    *(
                        info[k] if info[k] is not None else "—"
                        for k in ("gyro_gain", "advance", "paired_stops")
                    )
                )
            )
        if not h:
            return i18n.text(
                "Check D Max above D, vibration and three measured stops without a rebound alert."
            )
        return i18n.text(
            "D peaks on {0} stops. Lower D Max may weaken braking. Dynamic D activation is unconfirmed."
        ).format(h["evidence"]["count"])
    if row["gain"] == "Feedforward":
        if not h:
            return i18n.text(
                "Repeat isolated inputs in both directions with a steady hold, active F and motor headroom."
            )
        e = h["evidence"]
        message = (
            i18n.text(
                "Lag on {0}/{1} held inputs ({2} °/s). Higher F may increase overshoot."
            )
            if h["delta"] > 0
            else i18n.text(
                "Overshoot on {0}/{1} held inputs ({2} °/s). Lower F may slow response."
            )
        )
        return message.format(e["support"], e["count"], f"{abs(e['error_dps']):.1f}")
    return ""


def cells(row):
    values = [
        NAMES[row["axis"]],
        row["gain"],
        str(row["current"]) if row["current"] is not None else "—",
    ]
    p = row["proposal"]
    if not p and (h := row.get("hypothesis")):
        return [
            *values,
            i18n.text("Increase") if h["delta"] > 0 else i18n.text("Decrease"),
            i18n.text("{0} to {1}").format(h["lower"], h["upper"])
            if h.get("lower") != h.get("upper")
            else str(h["value"]),
            f"{h['delta']:+d}",
            str(h["value"]),
            i18n.text("Low confidence"),
        ]
    if not p:
        return [*values, "—", "—", "—", "—", REASONS[row["reason"]]]

    def interval(low, high, fmt):
        return (
            format(low, fmt)
            if low == high
            else (i18n.text("{0} to {1}").format(f"{low:{fmt}}", f"{high:{fmt}}"))
        )

    return [
        *values,
        i18n.text("Increase")
        if p["direction"] == "increase"
        else i18n.text("Decrease"),
        interval(p["lower"], p["upper"], "d"),
        interval(p["delta_lower"], p["delta_upper"], "+d"),
        str(p["first_trial"]),
        REASONS[row["reason"]],
    ]


class GainsPanel(QWidget):
    def __init__(self, advisor):
        super().__init__()
        self.advisor = advisor
        layout = QVBoxLayout(self)
        self.title = label()
        layout.addWidget(self.title)
        self.grid = table(
            [
                i18n.text("Axis"),
                i18n.text("Gain"),
                i18n.text("Current"),
                i18n.text("Direction"),
                i18n.text("Range"),
                i18n.text("Change"),
                i18n.text("First trial"),
                i18n.text("Decision"),
                i18n.text("Measure observed"),
            ]
        )
        header = self.grid.horizontalHeader()
        for column in (7, 8):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.grid.currentCellChanged.connect(self.select)
        layout.addWidget(self.grid, 1)
        self.detail = label()
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.proofs = QComboBox()
        row.addWidget(self.proofs, 1)
        self.open = QPushButton(i18n.text("See the frames"))
        self.open.clicked.connect(lambda: advisor.jump(self.proofs.currentData()))
        row.addWidget(self.open)
        self.check = QPushButton(i18n.text("See Control"))
        self.check.clicked.connect(lambda: advisor.follow(self.control))
        row.addWidget(self.check)
        self.verify = QPushButton(i18n.text("Freeze A/B range…"))
        self.verify.clicked.connect(self.freeze)
        row.addWidget(self.verify)
        self.clear()

    def freeze(self):
        row = self.rows[self.grid.currentRow()]
        self.advisor.verify_rule(row["axis"], "gain." + row["gain"])

    def clear(self):
        self.verify.setEnabled(False)
        self.grid.setRowCount(0)
        self.title.clear()
        self.detail.clear()
        self.proofs.clear()
        self.open.setEnabled(False)
        self.check.setEnabled(False)

    def present(self, report, axis):
        self.clear()
        self.rows = [
            row
            for row in report["plan"]["gains"]["rows"]
            if not axis or row["axis"] == axis
        ]
        self.context = report["context"]
        self.replay_plan = report["plan"]
        self.effort = report["plan"].get("effort", {})
        count = sum(bool(r["proposal"]) for r in self.rows)
        low = sum("hypothesis" in r for r in self.rows)
        self.title.setText(
            (
                i18n.text(
                    "Validated suggestions · {0}   Low-confidence suggestions · {1}. Review warnings before testing."
                ).format(f"{count}", f"{low}")
            )
            if low
            else (
                i18n.text("Suggestions · {0}. Test one change at a time.").format(
                    f"{count}"
                )
            )
            if count
            else i18n.text(
                "No validated range · Select a gain to examine measurements and prerequisites."
            )
        )
        lines = []
        for row in self.rows:
            data = (
                self.context.get(row["axis"], {}).get("gains", {}).get("readings", {})
            )
            key = row["target"]
            measure = data.get(key)
            text = "—"
            if measure:
                text = f"{METRIC_NAMES[key]} · {measure['value']:.3g} {measure['unit']}"
            lines.append([*cells(row), text])
        fill(self.grid, lines)
        self.grid.selectRow(
            next((i for i, r in enumerate(self.rows) if r["proposal"]), 0)
        )

    def select(self, index, *_):
        if index < 0:
            return
        row = self.rows[index]
        self.verify.setEnabled(
            bool(row["proposal"]) and self.advisor.selection.currentData() is None
        )
        gain, axis = row["gain"], row["axis"]
        data = self.context.get(axis, {}).get("gains", {}).get("readings", {})
        self.proofs.clear()
        metrics = dict.fromkeys((TARGET[gain], *GUARDS, *data))
        for key in metrics:
            if key in data:
                m = data[key]
                self.proofs.addItem(
                    f"{METRIC_NAMES[key]} · {m['value']:.3g} {m['unit']} · {m['count']}/{m['eligible']}",
                    m["reference"],
                )
        attacks = self.context.get(axis, {}).get("gains", {}).get("attacks")
        if gain == "Feedforward" and attacks:
            self.proofs.addItem(
                f"{i18n.text('Held input error')} · {attacks['error_dps']:+.1f} °/s · {attacks['count']}/{attacks['eligible']}",
                attacks["reference"],
            )
            self.proofs.setCurrentIndex(self.proofs.count() - 1)
        self.open.setEnabled(bool(self.proofs.count()))
        details = [row["parameter"], REASONS[row["reason"]], GUIDE[gain]]
        if review := self.effort.get(axis):
            self.proofs.addItem(
                i18n.text("Replay the longest Acro segment") + " ≥ 15 %",
                review["reference"],
            )
            self.open.setEnabled(True)
            details.append(review_text(review, details=gain in ("D", "D Max")))
        if h := row.get("hypothesis"):
            details.append(
                i18n.text(
                    "Low confidence · {0} → {1} ({2}). Unvalidated hypothesis. Review priority checks first."
                ).format(f"{h['current']}", f"{h['value']}", f"{h['delta']:+d}")
            )
        if note := trial_note(self.replay_plan, row["parameter"]):
            details.append(note)
            if peak_summary(self.replay_plan):
                self.proofs.addItem(
                    i18n.text("Show peak in curves"),
                    self.replay_plan["robustness"]["peak"]["reference"],
                )
                self.open.setEnabled(True)
        if note := extension_note(row, row.get("hypothesis")):
            details.append(note)
        self.control = next(
            (k for k in row["blocked_by"] if k in self.advisor.by_id), None
        )
        self.check.setEnabled(bool(self.control))
        if self.control:
            details.append(self.advisor.describe(self.control))
        elif row["blocked_by"]:
            details.append(i18n.text("Examine the mechanical peak of this axis."))
        elif row["reason"] == "missing_guard":
            details.append(
                i18n.text("To be completed · ")
                + ", ".join(
                    METRIC_NAMES[k]
                    for k in (TARGET[gain], *GUARDS)
                    if k not in data or data[k]["count"] != data[k]["eligible"]
                )
            )
        elif row["reason"] == "missing_term":
            details.extend(LIMITS[k] for k in row["limits"] if k in LIMITS)
        elif row["reason"] == "no_calibration":
            details.append(
                i18n.text("Comparable flights are missing where only this gain varies.")
            )
        elif p := row["proposal"]:
            details.append(
                i18n.text(
                    "Minimum effect studied · decrease in {0} {1} out of {2} · {3} A/B pairs."
                ).format(
                    f"{p['minimum_effect']:g}",
                    f"{data[p['target']]['unit']}",
                    f"{METRIC_NAMES[p['target']]}",
                    f"{len(p['evidence'])}",
                )
            )
            details.append(
                i18n.text(
                    "Calibration {0} · control {1} and return to {2} if a secondary indicator degrades."
                ).format(
                    f"{p['calibration']}",
                    f"{METRIC_NAMES[p['target']]}",
                    f"{p['current']}",
                )
            )
        if row["calibration"] is None and row["reason"] in (
            "blocked",
            "missing_guard",
            "missing_term",
        ):
            details.append(
                i18n.text("No independent calibration available for this setting.")
            )
        self.detail.setText(" · ".join(details))
