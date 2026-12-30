"""Closed, inspection-only validation contract. No write or tuning payloads."""

from dataclasses import dataclass
from math import isfinite

from pid_tune import i18n

from ..analysis.evidence import Parameter
from ..blackbox.firmware import ADVISOR_FAMILIES
from ..blackbox.settings import AXES, SETTINGS

PROFILE = "acro-advisor-v1"
FIRMWARE = "2025.12.x"


@dataclass(frozen=True, slots=True)
class Rule:
    rule_id: str
    regime: str
    parameters: tuple[str, ...]
    target_metric: str
    guard_metric: str
    required: str
    check: str
    alternative: str
    benefit: str
    tradeoff: str
    minimum: int = 1
    version: str = "1.0"


RULES = (
    Rule(
        "notches.rpm",
        "rpm",
        ("rpm_filter_harmonics", "motor_poles", "dshot_bidir"),
        "prominence_db",
        "width_hz",
        i18n.text("Persistent H1 track with known motor RPM and active telemetry."),
        i18n.text("Compare peak prominence and width across motors and axes."),
        i18n.text("Motors spinning at similar speeds can produce the same track."),
        i18n.text("Distinguish motor excitation from a fixed-frequency peak."),
        i18n.text("A shared track cannot identify a single motor."),
    ),
    Rule(
        "motors.low",
        "low",
        ("motor_output_limit",),
        "contact_ms",
        "margin_percent",
        i18n.text("Complete low-throttle stop with normalized motor commands."),
        i18n.text(
            "Compare output limits, eRPM and battery voltage while the motor is at its limit."
        ),
        i18n.text("Reaching the lower limit can be normal at zero throttle."),
        i18n.text("Check whether the lack of motor headroom is repeatable."),
        i18n.text("Motor commands do not measure thrust."),
    ),
    Rule(
        "filters.gyro",
        "mixed",
        ("gyro_lpf2_static_hz",),
        "delay_ms",
        "coherence",
        i18n.text(
            "Valid gyro signal pair with a slope estimated over five adjacent bins centered between 20 and 90 Hz."
        ),
        i18n.text(
            "Compare the apparent delay with noise levels and active filter stages."
        ),
        i18n.text("Channel timing differences can contribute to the delay."),
        i18n.text("Identify the frequency band to examine."),
        i18n.text(
            "The overall transfer function cannot isolate individual filter stages."
        ),
    ),
    Rule(
        "filters.attenuation",
        "mixed",
        ("gyro_lpf2_static_hz",),
        "attenuation_db",
        "coherence",
        i18n.text("Coherent bin with sufficient excitation between 100 and 400 Hz."),
        i18n.text("Check the spectra before and after filtering for weak attenuation."),
        i18n.text("An isolated peak may reflect brief excitation."),
        i18n.text("Identify frequencies that reach the filtered gyro signal."),
        i18n.text("The measured attenuation cannot be attributed to LPF2 alone."),
    ),
    Rule(
        "pid.stop",
        "mixed",
        ("{axis}PID.P",),
        "inverse_dps",
        "error_rms",
        i18n.text("Two complete stops on the same axis with active P gain."),
        i18n.text(
            "Compare reverse peaks with the setpoint, D term and motor headroom."
        ),
        i18n.text("Cross-axis inputs or saturation can contribute to rebound."),
        i18n.text("Identify stops to compare."),
        i18n.text("A peak alone cannot isolate the effect of P gain."),
        2,
    ),
    Rule(
        "feedforward.attack",
        "mixed",
        ("ff_weight.{axis}",),
        "f_peak",
        "attack_error",
        i18n.text(
            "Setpoint transition with an active F term and a simultaneous error measurement."
        ),
        i18n.text("Compare F and tracking error at RC input transitions."),
        i18n.text("RC smoothing can change the shape of the transition."),
        i18n.text("Separate feedforward from the closed-loop response."),
        i18n.text("Logged commands do not describe individual radio packets."),
    ),
    Rule(
        "transients.relax",
        "rise",
        ("iterm_relax",),
        "i_delta",
        "gyro_power",
        i18n.text("Throttle increase with unusual gyro energy and a logged I term."),
        i18n.text("Compare I-term changes and simultaneous commands at similar RPM."),
        i18n.text("Vibration or aerodynamic disturbances may dominate."),
        i18n.text("Check whether the integral term contributes."),
        i18n.text("A change in the I term does not prove integral buildup."),
    ),
    Rule(
        "yaw.feel",
        "mixed",
        ("rates.yaw", "rc_expo.yaw"),
        "rc_p95",
        "error_rms",
        i18n.text("Explicit pilot preference, RC input changes and yaw tracking."),
        i18n.text(
            "Compare RC input, setpoint and gyro response with the desired feel."
        ),
        i18n.text("Tracking can affect feel independently of the rates curve."),
        i18n.text("Separate pilot preference from tracking error."),
        i18n.text("Logged RC intervals do not establish the receiver update rate."),
    ),
)


@dataclass(frozen=True, slots=True)
class Proof:
    key: str
    value: float
    unit: str
    reference: str
    method: str


@dataclass(frozen=True, slots=True)
class Observation:
    count: int = 0
    eligible: int = 0
    basis: str = ""
    proofs: tuple[Proof, ...] = ()
    missing: str = "missing_evidence"
    limits: tuple[str, ...] = ()
    clean: bool = False


@dataclass(frozen=True, slots=True)
class Scope:
    axis: str
    regime: str


@dataclass(frozen=True, slots=True)
class Card:
    rule_id: str
    rule_version: str
    scope: Scope
    status: str
    reason: str
    parameters: tuple[Parameter, ...]
    evidence_ids: tuple[str, ...]
    count: int
    eligible: int
    basis: str
    limits: tuple[str, ...]
    observation_confidence: str
    action_confidence: str
    action: str | None
    direction: None = None

    def __post_init__(self):
        if self.direction is not None or self.action not in (None, "inspect"):
            raise ValueError(i18n.text("Read-only validation"))
        if self.status not in ("pending", "insufficient", "review", "no_deviation") or (
            self.action == "inspect"
        ) != (self.status == "review"):
            raise ValueError(i18n.text("Incompatibility State"))
        if self.status in ("review", "no_deviation") and (
            not self.evidence_ids
            or not self.eligible
            or not 0 <= self.count <= self.eligible
            or (self.status == "review" and not self.count)
        ):
            raise ValueError(i18n.text("Missing evidence"))


def parameter(settings, key):
    name, _, part = key.partition(".")
    raw = settings.get(name, {})
    state = raw.get("state", "missing")
    value = raw.get("value")
    spec = SETTINGS[name]
    if part:
        value = value.get(part) if isinstance(value, dict) else None
    if state in ("present", "zero", "disabled"):
        if (
            type(value) is not int
            or value < 0
            or raw.get("unit") != spec.unit
            or raw.get("source") != name
        ):
            state = "invalid"
        elif value == 0:
            state = "disabled" if spec.off_at_zero or name == "ff_weight" else "zero"
        elif state != "present":
            state = "invalid"
    return Parameter(
        key, value if type(value) is int else None, state, raw.get("source"), spec.unit
    )


UNITS = {
    "prominence_db": "dB",
    "width_hz": "Hz",
    "contact_ms": "ms",
    "margin_percent": "%",
    "delay_ms": "ms",
    "coherence": "ratio",
    "frequency": "Hz",
    "attenuation_db": "dB",
    "inverse_dps": "deg/s",
    "error_rms": "deg/s",
    "f_peak": "raw",
    "attack_error": "deg/s",
    "i_delta": "raw",
    "gyro_power": "(deg/s)²",
    "rc_p95": "ms",
}


def evaluate(rule, axis, family, settings, observation, objective=None):
    """Only evaluate measurements for the declared axis and setting components."""
    if (
        axis not in AXES
        or (rule.rule_id == "yaw.feel" and axis != "yaw")
        or rule not in RULES
    ):
        raise ValueError(i18n.text("Incompatibility Rule or Axis"))
    params = tuple(parameter(settings, k.format(axis=axis)) for k in rule.parameters)
    o = observation or Observation()
    keys = {p.key for p in o.proofs}
    if (
        len(keys) != len(o.proofs)
        or (o.clean and o.count)
        or not 0 <= o.count <= o.eligible
        or any(
            not isfinite(p.value)
            or p.unit != UNITS.get(p.key)
            or not p.reference
            or not p.method
            for p in o.proofs
        )
    ):
        raise ValueError(i18n.text("Invalid evidence"))
    status = "insufficient"
    invalid = next(
        (
            p
            for p in params
            if p.state != "present"
            and not (p.state == "zero" and p.key == "rc_expo.yaw")
        ),
        None,
    )
    if observation is None:
        status, reason = "pending", "analysis_pending"
    elif family not in ADVISOR_FAMILIES:
        reason = "unknown_firmware" if family == "unknown" else "unsupported_firmware"
    elif invalid:
        reason = f"{invalid.state}:{invalid.key}"
    elif rule.rule_id == "yaw.feel" and objective not in (
        "preserve",
        "responsive",
        "progressive",
    ):
        reason = "pilot_objective_required"
    elif (
        o.eligible < rule.minimum or not {rule.target_metric, rule.guard_metric} <= keys
    ):
        reason = o.missing
    elif o.clean and rule.rule_id in (
        "pid.stop",
        "motors.low",
        "filters.gyro",
        "filters.attenuation",
    ):
        status, reason = "no_deviation", "no_deviation_in_scope"
    elif o.count:
        status, reason = "review", "inspect_evidence"
    else:
        reason = o.missing
    links = tuple(f"{rule.rule_id}/{axis}/{p.key}" for p in o.proofs)
    return Card(
        rule.rule_id,
        rule.version,
        Scope(axis, rule.regime),
        status,
        reason,
        params,
        links,
        o.count,
        o.eligible,
        o.basis,
        o.limits + ("no_matched_control",),
        "limited" if links else "insufficient",
        "exploratory" if status == "review" else "insufficient",
        "inspect" if status == "review" else None,
    )
