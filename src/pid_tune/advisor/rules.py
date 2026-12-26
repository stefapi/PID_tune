"""Closed, inspection-only validation contract. No write or tuning payloads."""

from dataclasses import dataclass
from math import isfinite

from ..analysis.evidence import Parameter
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
        "Piste H1 persistante, régime mécanique connu et télémétrie active.",
        "Comparer le relief et la largeur du pic aux autres moteurs et axes.",
        "Des régimes voisins peuvent produire la même piste.",
        "Distinguer une excitation moteur d’un pic fixe.",
        "Une piste commune ne localise pas le moteur.",
    ),
    Rule(
        "motors.low",
        "low",
        ("motor_output_limit",),
        "contact_ms",
        "margin_percent",
        "Arrêt complet à gaz bas avec commande moteur normalisée.",
        "Comparer les bornes, les eRPM et la tension pendant le contact.",
        "Une borne basse peut être normale à gaz coupés.",
        "Isoler un manque de marge reproductible.",
        "Une commande moteur ne mesure pas la poussée.",
    ),
    Rule(
        "filters.gyro",
        "mixed",
        ("gyro_lpf2_static_hz",),
        "delay_ms",
        "coherence",
        "Paire gyro qualifiée et pente sur cinq raies voisines entre 20 et 90 Hz pour la raie centrale.",
        "Confronter le retard apparent au bruit et aux étages de filtrage actifs.",
        "Le décalage des voies peut contribuer au retard.",
        "Repérer la bande à examiner.",
        "Le transfert global ne sépare pas les étages.",
    ),
    Rule(
        "filters.attenuation",
        "mixed",
        ("gyro_lpf2_static_hz",),
        "attenuation_db",
        "coherence",
        "Raie cohérente et suffisamment excitée entre 100 et 400 Hz.",
        "Confronter la faible atténuation aux spectres avant et après filtrage.",
        "Une raie isolée peut refléter une excitation ponctuelle.",
        "Localiser les fréquences transmises au gyro filtré.",
        "L’atténuation mesurée ne peut être attribuée au seul LPF2.",
    ),
    Rule(
        "pid.stop",
        "mixed",
        ("{axis}PID.P",),
        "inverse_dps",
        "error_rms",
        "Deux arrêts complets du même axe et gain P actif.",
        "Comparer les pics inverses aux consignes, au D et aux marges moteur.",
        "Une sollicitation transverse ou une saturation peut contribuer au rebond.",
        "Identifier les arrêts à comparer.",
        "Le pic ne permet pas d’isoler le gain P.",
        2,
    ),
    Rule(
        "feedforward.attack",
        "mixed",
        ("ff_weight.{axis}",),
        "f_peak",
        "attack_error",
        "Front de consigne avec F actif mesuré et erreur simultanée.",
        "Confronter F et erreur de suivi aux fronts de la commande radio.",
        "Le lissage radio peut modifier la forme du front.",
        "Séparer avance et réponse de la boucle.",
        "La commande enregistrée ne décrit pas les paquets radio.",
    ),
    Rule(
        "transients.relax",
        "rise",
        ("iterm_relax",),
        "i_delta",
        "gyro_power",
        "Reprise de gaz avec énergie gyro atypique et terme I enregistré.",
        "Comparer la variation de I et les commandes simultanées à régime comparable.",
        "Une vibration ou une perturbation aérodynamique peut dominer.",
        "Vérifier le rôle éventuel de l’intégrale.",
        "Une variation de I ne prouve pas son accumulation.",
    ),
    Rule(
        "yaw.feel",
        "mixed",
        ("rates.yaw", "rc_expo.yaw"),
        "rc_p95",
        "error_rms",
        "Objectif pilote explicite, changements RC et suivi du lacet.",
        "Comparer commande, consigne et gyro au ressenti recherché.",
        "Le suivi peut modifier la sensation indépendamment de la courbe radio.",
        "Séparer préférence et erreur de suivi.",
        "Les intervalles RC ne donnent pas la cadence du récepteur.",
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
            raise ValueError("Validation en lecture seule")
        if self.status not in ("pending", "insufficient", "review", "no_deviation") or (
            self.action == "inspect"
        ) != (self.status == "review"):
            raise ValueError("État incompatible")
        if self.status in ("review", "no_deviation") and (
            not self.evidence_ids
            or not self.eligible
            or not 0 <= self.count <= self.eligible
            or (self.status == "review" and not self.count)
        ):
            raise ValueError("Preuve manquante")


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
        raise ValueError("Règle ou axe incompatible")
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
        raise ValueError("Preuve invalide")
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
    elif family != FIRMWARE:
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
