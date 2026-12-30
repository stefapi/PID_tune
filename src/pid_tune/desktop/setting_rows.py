"""Read-only explanations for the selected Blackbox session and Advisor plan."""

from dataclasses import dataclass

from ..advisor.advanced import KEYS as ADVANCED
from ..advisor.gains import KEYS
from ..advisor.rules import parameter
from ..analysis.chain import chain
from ..blackbox.settings import AXES
from .advanced import FAMILY, NOTES, STATUS
from .filter_advisor import LABELS, TEXT
from .gains import GUIDE, REASONS
from .guided_advisor import name

GAINS = {
    "P": (
        "Réactivité",
        "P corrige immédiatement l’écart entre le mouvement demandé et le mouvement mesuré.",
    ),
    "I": (
        "Maintien",
        "I compense les erreurs qui persistent, par exemple sous l’effet du vent.",
    ),
    "D": (
        "Amortissement",
        "D freine les changements rapides de rotation. Il peut aussi amplifier le bruit moteur.",
    ),
    "D Max": (
        "Amortissement dynamique",
        "Ce réglage limite la hausse du gain D pendant les mouvements rapides.",
    ),
    "Feedforward": (
        "Anticipation",
        "Le drone réagit au mouvement des manches avant que l’erreur de suivi augmente.",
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
    "rpm": "Le filtre RPM suit les fréquences de rotation des moteurs et leurs harmoniques.",
    "dyn_notch": "Ce filtre suit les pics de vibration qui se déplacent dans le spectre.",
    "tpa": "Le TPA réduit certains gains lorsque les gaz dépassent le seuil configuré.",
    "low_tpa": "Ce réglage module les gains à bas régime.",
    "gravity": "Anti-Gravity aide à maintenir l’attitude lors des variations de gaz.",
    "relax": "Ce mode limite l’accumulation du terme I pendant les mouvements rapides.",
    "idle": "Le ralenti dynamique vise un régime minimal lorsque vous coupez les gaz.",
    "radio": "Le lissage atténue les à-coups de la commande radio.",
    "motor_output_limit": "Cette limite fixe la sortie maximale des moteurs.",
    "rates": "Cette valeur règle la réponse aux manches selon le modèle de courbe radio choisi.",
}


@dataclass(frozen=True)
class Row:
    key: str
    label: str
    current: str
    role: str
    why: str
    tip: str
    decision: str = "Sans cible"
    target: str = "—"
    blockers: tuple[str, ...] = ()

    @property
    def exploratory(self):
        return self.decision == "Confiance faible"

    @property
    def tone(self):
        if self.exploratory:
            return "warn"
        if self.target != "—":
            return "good"
        return "warn" if self.decision in ("À vérifier", "Bloqué") else "neutral"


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
        or not 0 < h["value"] < current
        or h.get("delta") != h["value"] - current
    ):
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
        why = REASONS.get(reason, "Analyse indisponible") + "."
        decision = "Sans cible"
        target = "—"
        tip = GUIDE[key]
        if proposal := qualified(p, axis, r):
            low, high, trial = (proposal[k] for k in ("lower", "upper", "first_trial"))
            target = str(low) if low == high else f"{low} à {high}"
            decision = "À tester"
            why = f"Plage validée dans ce contexte. Premier essai à {trial} ({trial - p.value:+d})."
            tip = (
                "Modifiez uniquement ce gain puis comparez deux vols similaires. " + tip
            )
        elif value(p) == "—":
            decision = "Indisponible"
            why = "La valeur du journal est absente ou invalide."
        elif reason == "blocked":
            decision = "Bloqué"
            why = (
                "Contrôles prioritaires — "
                + ", ".join(name(k) for k in r["blocked_by"])
                + "."
            )
            tip = "Examinez ces contrôles avant de modifier le gain. " + tip
        elif reason == "qualified":
            why = (
                "La proposition ne correspond pas à la valeur enregistrée ou à cet axe."
            )
        elif reason == "inactive":
            decision = "Inactif"
        elif reason == "no_calibration":
            why = "Les mesures ne suffisent pas à valider une variation chiffrée pour ce gain."
        blockers = tuple(r["blocked_by"]) if reason == "blocked" else ()
        if (
            reason in ("blocked", "missing_guard", "no_calibration")
            and key in ("P", "I", "D")
            and p.state == "present"
            and (h := low_trial(r, p.key, p.value, [axis]))
        ):
            decision = "Confiance faible"
            target = str(h["value"])
            e = h["evidence"]
            if key == "P":
                why = f"Rebond observé ({e['rebound']:.1f} °/s). Réduire P peut limiter le rebond, au prix d’un suivi moins vif."
            elif key == "I":
                why = f"Variation de I lors des reprises de gaz (indicateur I · {e['i_delta']:.1f}). Réduire I peut limiter son accumulation et affaiblir le maintien."
            else:
                why = f"Vibrations et puissance D mesurée ({e['d_power']:.2g}). Réduire D peut diminuer le bruit mais augmenter les rebonds."
            why += f" Pas exploratoire de {h['delta']:+d}, sans calibration."
            if blockers:
                tip = (
                    "Avant tout essai, vérifier "
                    + ", ".join(name(k) for k in blockers)
                    + ". "
                    + GUIDE[key]
                )
        yield Row(key, key, value(p), role, why, tip, decision, target, blockers)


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
        signal = "du gyroscope" if key.startswith("gyro") else "du terme D"
        role = ROLES.get(
            key,
            f"Ce filtre réduit le bruit {signal}. Une coupure plus basse peut ajouter du retard.",
        )
        tip = "Comparez le bruit et le retard sur deux vols similaires avant de changer le filtrage."
        current = stage.setting if stage else "—"
        target = "—"
        decision = "Sans cible"
        why = TEXT.get(reason, "Analyse indisponible") + "."
        if not stage or stage.enabled is None:
            decision = "Indisponible"
            why = "La configuration de ce filtre ne peut pas être déterminée."
        elif not stage.enabled:
            current = "Désactivé"
            decision = "Inactif"
            why = "Ce filtre est désactivé sur le vol sélectionné."
        elif reason == "inspect":
            decision = "À vérifier"
            why = "Une piste de vibration a été détectée. Elle ne permet pas de choisir une nouvelle fréquence."
            tip = "Comparez les pics de vibration aux régimes des moteurs sur plusieurs plages de gaz."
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
                target = (str(low) if low == high else f"{low} à {high}") + " Hz"
                decision = "À tester"
                why = f"Plage commune aux trois axes. Premier essai à {trial} Hz ({trial - stage.cutoff:+d} Hz)."
                tip = "Comparez le bruit D, le suivi et la marge moteur sur les trois axes."
        elif reason == "simulation_only":
            decision = "Simulation"
            why = "La simulation estime l’effet d’une coupure. Elle ne valide aucune fréquence à essayer."
        if (
            stage
            and stage.modeled
            and reason == "simulation_only"
            and reports[key].get("kind") == stage.kind
            and reports[key].get("rate_hz") == stage.rate
            and (
                h := low_trial(reports[key], stage.sources[0], stage.cutoff, list(AXES))
            )
        ):
            target = f"{h['value']} Hz"
            decision = "Confiance faible"
            e = h["evidence"]
            axis_name = {"roll": "roulis", "pitch": "tangage", "yaw": "lacet"}[
                e["axis"]
            ]
            why = f"Pic à {e['frequency_hz']:.0f} Hz en {axis_name}. Coupure commune {h['delta']:+d} Hz. Simulation à ce pic · {e['attenuation_db']:.2f} dB d’atténuation en plus, avec {e['delay_ms']:.3f} ms de retard supplémentaire à 0 Hz."
            tip = "Vérifiez la mécanique, le filtre RPM et la marge moteur. Comparez ensuite le bruit D et le suivi sur les trois axes."
        yield Row(key, label, current, role, why, tip, decision, target)


def advanced(session, plan, axis):
    reports = {
        r["family"]: r
        for r in plan.get("advanced", {}).get("rows", [])
        if r.get("axis") in (None, axis)
    }
    params = session.get("parameters", {})
    for key, label in {
        **FAMILY,
        "motor_output_limit": "Limite moteur",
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
        why = STATUS.get(reason, "Valeur du journal sans recommandation chiffrée") + "."
        decision = "Sans cible"
        if current == "—":
            decision = "Indisponible"
            why = "La valeur du journal est absente ou invalide."
        else:
            if key == "idle":
                current = f"{p.value * 100} tr/min"
            elif key == "radio" and p.value in (0, 1):
                current = "Activé" if p.value else "Désactivé"
            elif key == "relax":
                current = {
                    0: "Désactivé",
                    1: "Roulis et tangage",
                    2: "Trois axes",
                    3: "RP incr.",
                    4: "RPY incr.",
                }.get(p.value, current)
            elif key in ("tpa", "low_tpa", "motor_output_limit"):
                current += " %"
                if "threshold_percent" in r:
                    why = f"Seuil de gaz à {r['threshold_percent']:g} %. " + why
            if reason == "inspect":
                decision = "À vérifier"
                why = why.replace(
                    "À examiner.",
                    "Les mesures seules ne déterminent pas une nouvelle valeur.",
                )
            elif reason in ("disabled", "smoothing_off") or p.state == "disabled":
                decision = "Inactif"
        tip = NOTES.get(
            key,
            "Comparez la marge moteur à gaz bas."
            if key == "motor_output_limit"
            else "Comparez la consigne au mouvement mesuré et au ressenti recherché.",
        )
        yield Row(key, label, current, ROLES[key], why, tip, decision)
