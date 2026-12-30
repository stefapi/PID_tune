"""Advanced Advisor observations and isolated classic TPA simulation."""

from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pid_tune import i18n

from ..advisor.advanced import tpa_interval, tpa_model, tpa_trial
from ..blackbox.settings import SETTINGS
from .events import NAMES
from .maneuvers import table
from .response import label
from .stop_response import fill

FAMILY = {
    "tpa": "TPA",
    "low_tpa": "Low TPA",
    "gravity": "Anti-Gravity",
    "relax": "I-Term Relax",
    "idle": "Dynamic Idle",
    "radio": i18n.text("Radio and smoothing"),
}
STATUS = {
    "inspect": i18n.text("To be considered"),
    "disabled": i18n.text("Off"),
    "missing_setting": i18n.text("Absent or invalid setting"),
    "invalid_setting": i18n.text("Incompatible adjustment"),
    "missing_gas": i18n.text("Throttle unavailable"),
    "missing_d": i18n.text("D missing or zero"),
    "missing_regime": i18n.text("Missing RPM or D"),
    "low_latch": i18n.text("Uncertain activation"),
    "missing_idle": i18n.text("Check eRPM, poles and throttle"),
    "missing_gesture": i18n.text("Missing maneuver or I"),
    "axis_excluded": i18n.text("Axis excluded from mode"),
    "missing_rc": i18n.text("Insufficient RC variations"),
    "smoothing_off": i18n.text("Disabled smoothing"),
    "missing_cutoffs": i18n.text("Cutoffs not logged"),
    "unsupported_firmware": i18n.text("Unsupported firmware", context="advanced"),
    "invalid_clock": i18n.text("Invalid clock"),
    "no_free_flight": i18n.text("No free Acro segment"),
}
METRIC = {
    "below": i18n.text("D RMS below threshold"),
    "above": i18n.text("D RMS above"),
    "rise": i18n.text("Median ascent"),
    "fall": i18n.text("Median downwards"),
    "attack": i18n.text("Median attack"),
    "rpm_p05": i18n.text("P05 of the slowest motor"),
    "below_idle": i18n.text("Frames below target"),
    "rc_p95": i18n.text("P95 between RC changes"),
    "error_rms": i18n.text("RMS error"),
}
NOTES = {
    "tpa": i18n.text(
        "Compare similar maneuvers on either side of the threshold at intervals of at least 100 ms. Throttle boost can make the logged throttle differ from the TPA input."
    ),
    "low_tpa": i18n.text(
        "If Always is off, Low TPA may deactivate after the first threshold crossing. This simulation assumes Low TPA is active."
    ),
    "gravity": i18n.text(
        "Compare I-term changes during complete throttle rises and drops at similar setpoints. The logged gain does not prove that Anti-Gravity activated."
    ),
    "relax": i18n.text(
        "Compare rapid stick inputs with similar errors. I-term variation alone cannot isolate the effect of I-term Relax."
    ),
    "idle": i18n.text(
        "Throttle ≤ 5% for at least 50 ms, all motors logged. Compare the passages before concluding. A brief drop below the target does not show a stall."
    ),
    "radio": i18n.text(
        "Intervals between RC changes depend on the pilot and smoothing. They do not measure radio packet rate. The log header lists active cutoffs."
    ),
}


def shared_trial(session, plan):
    data = plan.get("advanced", {})
    h = data.get("hypothesis")
    if (
        h
        and not data.get("reason")
        and not plan.get("synthesis", {}).get("conflicts")
        and session.get("capabilities", {}).get("clock_valid")
        and session.get("free_flight_ranges")
        and h == tpa_trial(session, data["rows"])
    ):
        return h
    return None


def tpa_note(row, h):
    if h:
        e = h["evidence"]
        mode = i18n.text("P and D") if e["mode"] == 0 else "D"
        span = (
            str(h["lower"])
            if h["lower"] == h["upper"]
            else f"{h['lower']}–{h['upper']}"
        )
        return (
            i18n.text(
                "Shared TPA {0} % (+1). Keep the breakpoint at {1}. More attenuation of {2} may weaken tracking."
            ).format(span, e["breakpoint"], mode)
            + " "
            + i18n.text(
                "{0} · gyro and D peaks near {1} Hz at {2} % throttle. Stronger oscillations in {3}/{4} pairs."
            ).format(
                NAMES[e["axis"]],
                f"{e['frequency_hz']:.0f}",
                f"{e['gas_percent']:.0f}",
                e["support"],
                e["valid"],
            )
        )
    if row["reason"] != "inspect":
        return ""
    e = row.get("contrast", {})
    if not e.get("valid") or e["valid"] != e["pairs"]:
        return i18n.text(
            "Need steady throttle, similar stick inputs, motor headroom and complete gyro and D recordings."
        )
    return i18n.text(
        "High throttle · {0}/{1} comparable pairs show stronger oscillations. At least 3 such pairs and 75% agreement are required."
    ).format(e.get("support", 0), e.get("valid", 0))


def setting(row):
    p = row["parameters"]
    if "threshold_percent" in row:
        rate = p["tpa_rate" if row["family"] == "tpa" else "tpa_low_rate"]
        return i18n.text("{0} % · threshold {1} %").format(
            f"{rate}", f"{row['threshold_percent']:g}"
        )
    if "target_rpm" in row:
        return i18n.text("{0} rpm").format(f"{row['target_rpm']}")
    if row["family"] == "radio":
        active = p.get("rc_smoothing_active_cutoffs_ff_sp_thr")
        if p["rc_smoothing"] == 1 and active:
            return i18n.text("Setpoint {0} · throttle {1} Hz").format(
                f"{active['setpoint']}", f"{active['throttle']}"
            )
    if row["family"] == "relax":
        modes = {
            0: i18n.text("Stop"),
            1: "RP",
            2: "RPY",
            3: "RP incr.",
            4: "RPY incr.",
        }
        if p.get("iterm_relax_cutoff") and p["iterm_relax"] in modes:
            return f"{modes[p['iterm_relax']]} · {p['iterm_relax_cutoff']} Hz"
    v = next(iter(p.values()))
    return "—" if v is None else str(v)


def measure(m):
    unit = {
        "raw": i18n.text("raw"),
        "rpm": i18n.text("rpm"),
        "deg/s": "°/s",
    }.get(m["unit"], m["unit"])
    return f"{METRIC[m['key']]} {m['value']:.4g} {unit}"


def parameters(row):
    result = []
    for key, v in row["parameters"].items():
        if isinstance(v, dict):
            axis = row["axis"]
            v = v[axis] if axis in v else " / ".join(f"{k} {n}" for k, n in v.items())
        unit = SETTINGS[key].unit
        suffix = " " + unit if unit not in ("raw", "enum", "bool", "count") else ""
        result.append(
            f"{key} = {v}{suffix}"
            if v is not None
            else (i18n.text("{0} unknown").format(f"{key}"))
        )
    return "  ·  ".join(result)


class AdvancedPanel(QWidget):
    def __init__(self, advisor):
        super().__init__()
        self.advisor = advisor
        layout = QVBoxLayout(self)
        self.title = label()
        layout.addWidget(self.title)
        self.grid = table(
            [
                i18n.text("Function"),
                i18n.text("Axis"),
                i18n.text("Setting"),
                i18n.text("Comments"),
                i18n.text("State"),
            ]
        )
        header = self.grid.horizontalHeader()
        for index in (0, 1, 2, 4):
            header.setSectionResizeMode(index, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.grid, 1)
        self.grid.currentCellChanged.connect(self.choose)
        self.detail = label()
        layout.addWidget(self.detail)
        self.note = label()
        layout.addWidget(self.note)
        line = QHBoxLayout()
        layout.addLayout(line)
        self.proofs = QComboBox()
        line.addWidget(self.proofs, 1)
        self.open = QPushButton(i18n.text("See the frames"))
        self.open.clicked.connect(lambda: advisor.jump(self.proofs.currentData()))
        line.addWidget(self.open)
        self.model = QWidget()
        layout.addWidget(self.model)
        stack = QVBoxLayout(self.model)
        stack.setContentsMargins(0, 0, 0, 0)
        line = QHBoxLayout()
        stack.addLayout(line)

        def control(name):
            line.addWidget(QLabel(name))
            box = QDoubleSpinBox()
            box.setAccessibleName(name)
            box.setRange(0, 100)
            box.setSuffix(" %")
            line.addWidget(box)
            box.valueChanged.connect(self.simulate)
            return box

        self.gas = control(i18n.text("Theoretical throttle"))
        self.target = control(i18n.text("Desired attenuation"))
        self.tolerance = control(i18n.text("Tolerance ± points"))
        self.simulation = label()
        stack.addWidget(self.simulation)
        self.clear()

    def clear(self, message=""):
        self.grid.setRowCount(0)
        self.rows = []
        self.title.setText(message)
        self.choose(-1)

    def present(self, report, axis):
        self.clear()
        data = report["plan"]["advanced"]
        if data["reason"]:
            self.title.setText(STATUS[data["reason"]])
            return
        self.title.setText(
            i18n.text(
                "Free Acro measures · Select a line to examine the evidence. No validated setting changes."
            )
        )
        self.hint = shared_trial(self.advisor.session, report["plan"])
        self.rows = [r for r in data["rows"] if not axis or r["axis"] in (axis, None)]
        lines = []
        for r in self.rows:
            lines.append(
                [
                    FAMILY[r["family"]],
                    NAMES.get(r["axis"], i18n.text("All")),
                    setting(r),
                    " · ".join(map(measure, r["measures"])) or "—",
                    i18n.text("Low confidence") + f" · {self.hint['value']} %"
                    if r["family"] == "tpa" and self.hint
                    else STATUS[r["reason"]],
                ]
            )
        fill(self.grid, lines)
        if lines:
            self.grid.selectRow(0)

    def choose(self, index, *_):
        self.row = None
        self.model.hide()
        self.simulation.clear()
        self.note.clear()
        self.detail.clear()
        self.proofs.clear()
        self.open.setEnabled(False)
        if index < 0:
            return
        row = self.rows[index]
        self.detail.setText(parameters(row))
        note = NOTES[row["family"]]
        if "threshold_percent" in row:
            mode = i18n.text("P and D") if row["parameters"]["tpa_mode"] == 0 else "D"
            note = (i18n.text("TPA on {0}. ").format(f"{mode}")) + note
        if row.get("poles"):
            source = {
                "correction": i18n.text("local correction"),
                "header": i18n.text("log"),
            }.get(row["origin"], row["origin"])
            note += i18n.text(" Conversion with {0} ({1}).").format(
                f"{row['poles']}", f"{source}"
            )
        if row["family"] == "tpa":
            note += " " + tpa_note(row, self.hint)
        self.note.setText(note)
        for m in row["measures"]:
            self.proofs.addItem(f"{measure(m)} · n = {m['count']}", m["reference"])
        if row["family"] == "tpa" and (
            self.hint or row.get("contrast", {}).get("support")
        ):
            e = self.hint["evidence"] if self.hint else row["contrast"]
            axis = e.get("axis", row["axis"])
            for side, (key, gas) in enumerate(
                (
                    ("below", "reference_gas_percent"),
                    ("above", "gas_percent"),
                )
            ):
                self.proofs.addItem(
                    f"{NAMES[axis]} · {e[gas]:.1f} % · 80–250 Hz · D RMS {e['d_rms'][side]:.2f} · {e['gyro_rms_dps'][side]:.2f} °/s",
                    e[key],
                )
            self.proofs.setCurrentIndex(self.proofs.count() - 1)
        self.open.setEnabled(bool(self.proofs.count()))
        if row.get("model"):
            self.low = row["family"] == "low_tpa"
            values = row["parameters"]
            self.rate = values["tpa_low_rate" if self.low else "tpa_rate"]
            self.bp = values["tpa_low_breakpoint" if self.low else "tpa_breakpoint"]
            self.gas.setValue(
                row["threshold_percent"] / 2
                if self.low
                else (100 + row["threshold_percent"]) / 2
            )
            self.target.setValue(max(0, self.rate / 2))
            self.tolerance.setValue(0)
            self.row = row
            self.model.show()
            self.simulate()

    def simulate(self):
        if not self.row:
            return
        gas = self.gas.value()
        factor = tpa_model(self.rate, self.bp, gas, low=self.low)
        limits = tpa_interval(
            self.bp, gas, self.target.value(), self.tolerance.value(), low=self.low
        )
        msg = i18n.text(
            "Classic TPA simulation · current branch factor ×{0} · "
        ).format(f"{factor:.3f}")
        if limits:
            a, b = limits
            msg += i18n.text(
                "simulated rate {0}–{1} % (change {2} to {3} points)"
            ).format(f"{a}", f"{b}", f"{a - self.rate:+}", f"{b - self.rate:+}")
        else:
            msg += i18n.text("no rate matches this throttle level and target")
        self.simulation.setText(msg)
