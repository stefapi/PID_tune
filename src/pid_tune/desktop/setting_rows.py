"""Read-only explanations for the selected Blackbox session and Advisor plan."""

from dataclasses import dataclass

from pid_tune import i18n

from ..advisor.advanced import KEYS as ADVANCED
from ..advisor.filters import trial_domain
from ..advisor.gains import KEYS
from ..advisor.rules import parameter
from ..analysis.chain import chain
from ..blackbox.settings import AXES
from .advanced import FAMILY, NOTES, STATUS, shared_trial, tpa_note
from .effort import review_text
from .filter_advisor import LABELS, TEXT, dynamic_note, filter_range
from .gains import GUIDE, REASONS, extension_note
from .guided_advisor import name
from .robustness import trial_note

GAINS = {
    "P": (
        i18n.text("Responsiveness"),
        i18n.text(
            "P immediately corrects the difference between the requested movement and the measured movement."
        ),
    ),
    "I": (
        i18n.text("Attitude hold"),
        i18n.text(
            "I compensates for errors that persist, for example under the influence of wind."
        ),
    ),
    "D": (
        i18n.text("Damping"),
        i18n.text(
            "D inhibits rapid rotation changes. It can also amplify motor noise."
        ),
    ),
    "D Max": (
        i18n.text("Dynamic damping"),
        i18n.text("This setting limits the increase in D gain during fast movements."),
    ),
    "Feedforward": (
        i18n.text("Feedforward"),
        i18n.text(
            "Feedforward responds to stick input before a tracking error develops."
        ),
    ),
}
ROUTES = {
    "pid.stop": (0, "P"),
    "feedforward.attack": (0, "Feedforward"),
    "notches.rpm": (1, "rpm"),
    "filters.gyro": (1, "gyro_lpf2"),
    "filters.attenuation": (1, "gyro_lpf2"),
    "motors.low": (2, "motor_output_limit"),
    "transients.relax": (2, "relax"),
    "yaw.feel": (2, "rates"),
}
ROLES = {
    "rpm": i18n.text(
        "The RPM filter tracks motor rotation frequencies and their harmonics."
    ),
    "dyn_notch": i18n.text(
        "This filter follows the vibration peaks that move in the spectrum."
    ),
    "tpa": i18n.text(
        "TPA reduces some gains when the throttle exceeds the set threshold."
    ),
    "low_tpa": i18n.text("This setting adjusts gains at low throttle."),
    "gravity": i18n.text(
        "Anti-Gravity helps maintain attitude during throttle variations."
    ),
    "relax": i18n.text(
        "This mode limits the accumulation of term I during rapid movements."
    ),
    "idle": i18n.text("Dynamic idle maintains a minimum motor speed at low throttle."),
    "radio": i18n.text("RC smoothing reduces abrupt changes in stick commands."),
    "motor_output_limit": i18n.text("This limit sets the maximum motor output."),
    "rates": i18n.text(
        "Rates define how stick movements translate into commanded rotation rates."
    ),
}


@dataclass(frozen=True)
class Row:
    key: str
    label: str
    current: str
    role: str
    why: str
    tip: str
    decision: str = i18n.text("No target")
    target: str = "—"
    blockers: tuple[str, ...] = ()
    dynamic: bool = False

    @property
    def exploratory(self):
        return self.decision == i18n.text("Low confidence")

    @property
    def tone(self):
        if self.exploratory:
            return "warn"
        if self.target != "—":
            return "good"
        return (
            "warn"
            if self.decision in (i18n.text("To be checked"), i18n.text("Blocked"))
            else "neutral"
        )


def value(p):
    return str(p.value) if p.state in ("present", "disabled", "zero") else "—"


def qualified(p, axis, row, *, shared=False):
    proposal = row.get("proposal") or {}
    if (
        p.state != "present"
        or row.get("reason") != "qualified"
        or row.get("blocked_by")
        or row.get("parameter") != p.key
        or row.get("current") != p.value
        or proposal.get("confidence") != "validated_in_domain"
        or proposal.get("axes") != (list(AXES) if shared else [axis])
        or proposal.get("parameter") != p.key
        or proposal.get("current") != p.value
    ):
        return None
    low, high, trial = (proposal.get(k) for k in ("lower", "upper", "first_trial"))
    if (
        all(type(v) is int for v in (low, high, trial))
        and 0 < low <= trial <= high
        and not low <= p.value <= high
    ):
        return proposal
    return None


def low_trial(row, key, current, axes):
    h = row.get("hypothesis")
    if (
        not h
        or row.get("proposal")
        or h.get("confidence") != "low"
        or row.get("parameter") != key
        or h.get("parameter") != key
        or h.get("axes") != axes
        or h.get("current") != current
        or row.get("current") != current
        or type(h.get("value")) is not int
        or type(current) is not int
        or h["value"] <= 0
        or h["value"] == current
        or h.get("delta") != h["value"] - current
    ):
        return None
    if h["value"] > current and not (
        row.get("gain") == "Feedforward"
        and h.get("reason") == "ff_lag"
        and row.get("reason") == "no_calibration"
        and not row.get("blocked_by")
        and h["value"] <= 200
    ):
        return None
    if "gain" in row:
        ends = sorted((current + (1 if h["delta"] > 0 else -1), h["value"]))
        if abs(h["delta"]) > max(1, round(current * 0.03)) or ends != [
            h.get("lower"),
            h.get("upper"),
        ]:
            return None
    return h


def gains(session, plan, axis):
    rows = {
        r["gain"]: r
        for r in plan.get("gains", {}).get("rows", [])
        if r.get("axis") == axis
    }
    for key, template in KEYS.items():
        p = parameter(session.get("parameters", {}), template.format(axis=axis))
        r = rows.get(key, {})
        reason = r.get("reason")
        _, role = GAINS[key]
        why = REASONS.get(reason, i18n.text("Analysis not available")) + "."
        decision = i18n.text("No target")
        target = "—"
        tip = GUIDE[key]
        if proposal := qualified(p, axis, r):
            low, high, trial = (proposal[k] for k in ("lower", "upper", "first_trial"))
            target = (
                str(low)
                if low == high
                else (i18n.text("{0} to {1}").format(f"{low}", f"{high}"))
            )
            decision = i18n.text("To be tested")
            why = i18n.text(
                "Validated in this context. First try at {0} ({1})."
            ).format(f"{trial}", f"{trial - p.value:+d}")
            tip = (
                i18n.text("Change only this gain and compare two similar flights. ")
                + tip
            )
        elif value(p) == "—":
            decision = i18n.text("Not available")
            why = i18n.text("The logged value is missing or invalid.")
        elif reason == "blocked":
            decision = i18n.text("Blocked")
            why = (
                i18n.text("Priority checks — ")
                + ", ".join(name(k) for k in r["blocked_by"])
                + "."
            )
            tip = i18n.text("Review these controls before changing the gain. ") + tip
        elif reason == "qualified":
            why = i18n.text(
                "The proposal does not correspond to the recorded value or to this axis."
            )
        elif reason == "inactive":
            decision = i18n.text("Inactive")
        elif reason == "no_calibration":
            why = i18n.text(
                "Measurements are not sufficient to validate a numerical variation for this gain."
            )
        blockers = tuple(r["blocked_by"]) if reason == "blocked" else ()
        if (
            reason in ("blocked", "missing_guard", "no_calibration")
            and r.get("gain") == key
            and p.state == "present"
            and (h := low_trial(r, p.key, p.value, [axis]))
            and (
                key != "D Max"
                or (
                    (base := parameter(session["parameters"], f"{axis}PID.D")).state
                    == "present"
                    and base.value == h["evidence"]["base"]
                    and 0 < base.value < h["value"]
                )
            )
        ):
            decision = i18n.text("Low confidence")
            target = str(h["value"])
            e = h["evidence"]
            if key == "P":
                why = i18n.text(
                    "Rebound observed ({0} °/s). Lower P may reduce rebound but make tracking less responsive."
                ).format(f"{e['rebound']:.1f}")
            elif key == "I":
                why = i18n.text(
                    "I-term change during throttle increases ({0}). Lower I may reduce buildup but weaken attitude hold."
                ).format(f"{e['i_delta']:.1f}")
            elif key == "D":
                why = i18n.text(
                    "Vibration and D-term power ({0}). Lower D may reduce noise but increase rebound."
                ).format(f"{e['d_power']:.2g}")
            else:
                why = extension_note(r, h)
            if h["lower"] != h["upper"]:
                why += " " + i18n.text("Exploratory range {0}–{1}.").format(
                    h["lower"], h["upper"]
                )
            why += i18n.text(" Exploratory step of {0}, without calibration.").format(
                f"{h['delta']:+d}"
            )
            if blockers:
                tip = (
                    i18n.text("Before testing, check ")
                    + ", ".join(name(k) for k in blockers)
                    + ". "
                    + GUIDE[key]
                )
        elif note := extension_note(r):
            why += " " + note
        if target != "—" and (note := trial_note(plan, p.key)):
            why += " " + note
        if key in ("D", "D Max") and "d_min" in session.get("parameters", {}).get(
            "d_max", {}
        ).get("derived_from", ()):
            tip += " " + i18n.text(
                "Betaflight 4.x · When D Min is active, D Min is the base and the logged PID D is the ceiling."
            )
        if key != "I" and (review := plan.get("effort", {}).get(axis)):
            tip += "\n" + review_text(review, details=key in ("D", "D Max"))
        yield Row(key, key, value(p), role, why, tip, decision, target, blockers)


def filter_hint(session, stage, row):
    if not row.get("hypothesis") or not (domain := trial_domain(session, stage, row)):
        return None
    model, lower, _ = domain
    h = low_trial(row, row["parameter"], model.cutoff, list(AXES))
    reason = "dynamic_max" if row["reason"] == "dynamic" else "filter_noise"
    if (
        not h
        or h.get("reason") != reason
        or h.get("unit") != "Hz"
        or h.get("lower") != lower
        or h["value"] != lower
        or type(h.get("upper")) is not int
        or not lower <= h["upper"] < model.cutoff
        or h.get("evidence", {}).get("minimum_hz") != row.get("minimum")
        or not h.get("evidence", {}).get("peaks")
    ):
        return None
    return h


def filters(session, plan, axis):
    data = plan.get("filters", {})
    reports = {
        r["stage"]: r
        for group in ("stages", "notches")
        for r in data.get(group, [])
        if r.get("axis") in (None, axis)
    }
    stages = {s.key: s for s in chain(session).stages}
    for key, label in LABELS.items():
        stage = stages.get(key)
        reason = reports.get(key, {}).get("reason")
        signal = i18n.text("gyro") if key.startswith("gyro") else i18n.text("D-term")
        role = ROLES.get(
            key,
            (
                i18n.text(
                    "This filter reduces {0} noise. A lower cutoff can add delay."
                ).format(f"{signal}")
            ),
        )
        tip = i18n.text(
            "Compare noise and delay on two similar flights before changing filtering."
        )
        current = stage.setting if stage else "—"
        target = "—"
        decision = i18n.text("No target")
        why = TEXT.get(reason, i18n.text("Analysis not available")) + "."
        if not stage or stage.enabled is None:
            decision = i18n.text("Not available")
            why = i18n.text("The configuration of this filter cannot be determined.")
        elif not stage.enabled:
            current = i18n.text("Off")
            decision = i18n.text("Inactive")
            why = i18n.text("This filter is disabled on the selected flight.")
        elif reason == "inspect":
            decision = i18n.text("To be checked")
            why = i18n.text("A vibration peak alone cannot determine a new cutoff.")
            tip = i18n.text(
                "Compare vibration peaks to motor speeds over several throttle ranges."
            )
        elif reason == "qualified" and stage.modeled:
            report = reports[key]
            param = parameter(session["parameters"], stage.sources[0])
            proposal = qualified(param, axis, report, shared=True)
            accepted = plan.get("synthesis", {}).get("proposals", {}).get(param.key)
            if (
                proposal
                and proposal == accepted
                and proposal.get("unit") == "Hz"
                and proposal["current"] == stage.cutoff
            ):
                low, high, trial = (
                    proposal[k] for k in ("lower", "upper", "first_trial")
                )
                target = (
                    str(low)
                    if low == high
                    else (i18n.text("{0} to {1}").format(f"{low}", f"{high}"))
                ) + " Hz"
                decision = i18n.text("To be tested")
                why = i18n.text(
                    "Range common to all three axes. {0} Hz ({1} Hz)."
                ).format(f"{trial}", f"{trial - stage.cutoff:+d}")
                if note := trial_note(plan, param.key):
                    why += " " + note
                tip = i18n.text(
                    "Compare D-term noise, tracking and motor margin on all three axes."
                )
        elif reason == "simulation_only":
            decision = i18n.text("Simulation")
            why = i18n.text(
                "The simulation estimates how the cutoff affects filtering. It cannot validate a new cutoff on its own."
            )
        dynamic = bool(
            stage and stage.enabled and stage.cutoff is None and key.endswith("_lpf1")
        )
        if dynamic and reports.get(key, {}).get("minimum"):
            why += " " + dynamic_note()
        if stage and (h := filter_hint(session, stage, reports.get(key, {}))):
            target = ("max. " if dynamic else "") + f"{h['value']} Hz"
            decision = i18n.text("Low confidence")
            e = h["evidence"]
            axis_name = {
                "roll": i18n.text("roll"),
                "pitch": i18n.text("pitch"),
                "yaw": i18n.text("yaw"),
            }[e["axis"]]
            why = i18n.text(
                "Peak at {0} Hz in {1}. Shared cutoff {2} Hz. Simulation at this peak · {3} dB in addition, with {4} ms of additional delay at 0 Hz."
            ).format(
                f"{e['frequency_hz']:.0f}",
                f"{axis_name}",
                f"{h['delta']:+d}",
                f"{e['attenuation_db']:.2f}",
                f"{e['delay_ms']:.3f}",
            )
            why += " " + filter_range(h)
            if note := trial_note(plan, h["parameter"]):
                why += " " + note
            tip = i18n.text(
                "Check the mechanics, the RPM filter and the motor margin. Then compare the D-term noise and the tracking on the three axes."
            )
        if stage and stage.enabled and (review := plan.get("effort", {}).get(axis)):
            tip += "\n" + review_text(review, details=True)
        yield Row(
            key, label, current, role, why, tip, decision, target, dynamic=dynamic
        )


def advanced(session, plan, axis):
    reports = {
        r["family"]: r
        for r in plan.get("advanced", {}).get("rows", [])
        if r.get("axis") in (None, axis)
    }
    params = session.get("parameters", {})
    for key, label in {
        **FAMILY,
        "motor_output_limit": i18n.text("Motor limit"),
        "rates": "Rates",
    }.items():
        source = (
            ADVANCED[key][0]
            if key in ADVANCED
            else f"rates.{axis}"
            if key == "rates"
            else key
        )
        p = parameter(params, source)
        current = value(p)
        r = reports.get(key, {})
        reason = r.get("reason")
        why = (
            STATUS.get(
                reason,
                i18n.text("Value of log without numerical recommendation"),
            )
            + "."
        )
        decision = i18n.text("No target")
        if current == "—":
            decision = i18n.text("Not available")
            why = i18n.text("The logged value is missing or invalid.")
        else:
            if key == "idle":
                current = i18n.text("{0} rpm").format(f"{p.value * 100}")
            elif key == "radio" and p.value in (0, 1):
                current = i18n.text("Enabled") if p.value else i18n.text("Off")
            elif key == "relax":
                current = {
                    0: i18n.text("Off"),
                    1: i18n.text("Roll and pitch"),
                    2: i18n.text("Three axes"),
                    3: "RP incr.",
                    4: "RPY incr.",
                }.get(p.value, current)
            elif key in ("tpa", "low_tpa", "motor_output_limit"):
                current += " %"
                if "threshold_percent" in r:
                    why = (
                        i18n.text("Throttle threshold at {0} %. ").format(
                            f"{r['threshold_percent']:g}"
                        )
                    ) + why
            if reason == "inspect":
                decision = i18n.text("To be checked")
                why = why.replace(
                    i18n.text("To be considered."),
                    i18n.text("Measurements alone do not determine a new value."),
                )
            elif reason in ("disabled", "smoothing_off") or p.state == "disabled":
                decision = i18n.text("Inactive")
        tip = NOTES.get(
            key,
            i18n.text("Compare the low throttle motor margin.")
            if key == "motor_output_limit"
            else i18n.text(
                "Compare the set to the measured motion and the desired feel."
            ),
        )
        target = "—"
        if key == "tpa" and r and p.state == "present":
            hint = shared_trial(session, plan)
            if hint:
                decision = i18n.text("Low confidence")
                target = f"{hint['value']} %"
                why = tpa_note(r, hint)
                if note := trial_note(plan, hint["parameter"]):
                    why += " " + note
            else:
                why += " " + tpa_note(r, None)
        yield Row(key, label, current, ROLES[key], why, tip, decision, target)
