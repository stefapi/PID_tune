"""Read-only, French pilot summary of a single Acro session. No new thresholds."""

from dataclasses import dataclass

from ..blackbox.settings import AXES

AXIS = {"roll": "roulis", "pitch": "tangage", "yaw": "lacet"}
GROUPS = (
    ("Arrêts de rotation", ("pid.stop",)),
    ("Suivi et reprise des gaz", ("feedforward.attack", "transients.relax")),
    ("Vibrations", ("notches.rpm",)),
    ("Marge moteur à gaz bas", ("motors.low",)),
    ("Filtrage", ("filters.gyro", "filters.attenuation")),
)
PRIORITIES = {
    "notches.rpm": (
        "Des vibrations liées au régime moteur",
        "Une vibration suit la vitesse des moteurs. Comparez les axes avant de modifier les filtres. Ce signal ne désigne pas un moteur défectueux.",
    ),
    "motors.low": (
        "Une commande moteur atteint sa limite",
        "À faible gaz, un moteur atteint une borne pendant un arrêt. Comparez les arrêts similaires avant de conclure à un manque de puissance.",
    ),
    "pid.stop": (
        "Un rebond possible après une rotation",
        "Le drone repart brièvement en sens inverse. Vérifiez le mouvement du manche et la marge moteur avant de toucher aux PID.",
    ),
    "filters.gyro": (
        "Un retard du gyroscope à vérifier",
        "Le signal filtré semble décalé dans le temps. Comparez les mesures avant et après filtrage pour en comprendre la cause.",
    ),
    "filters.attenuation": (
        "Des vibrations traversent le filtrage",
        "Certaines fréquences sont peu atténuées. Vérifiez si ce phénomène se répète avant de modifier un filtre.",
    ),
    "feedforward.attack": (
        "Le début des rotations est à vérifier",
        "Un écart apparaît quand vous bougez le manche. Comparez la commande et la réaction du drone sur plusieurs gestes.",
    ),
    "transients.relax": (
        "Des mouvements à la reprise des gaz",
        "Le gyroscope enregistre une agitation pendant la reprise. Vérifiez si une rotation était demandée au même moment.",
    ),
}


@dataclass(frozen=True)
class Finding:
    title: str
    detail: str
    status: str
    tone: str = "neutral"
    # Either the exact check in the Advisor plan or a measurement in the expert grid.
    target: str | tuple[int, int] | None = None


def visible_checks(report, hidden):
    plan = report.get("plan", {})
    return {
        key: plan["checks"][key]["status"]
        for key in plan.get("order", ())
        if key not in hidden
    }


def priority(checks):
    return next(
        (key for key, state in checks.items() if state in ("recommended", "confirm")),
        None,
    )


def summary(results, checks, waiting):
    """Preserve the Advisor order. Never infer good health from missing evidence."""
    rows = []
    for title, rules in GROUPS:
        group = {
            key: state for key, state in checks.items() if key.split("/")[0] in rules
        }
        top = priority(group)
        blocked = next((k for k, v in group.items() if v == "blocked"), None)
        target = top or blocked or next(iter(group), None)
        if top:
            status, tone = "À examiner", "warn"
        elif blocked:
            status, tone = "À revoir ensuite", "warn"
        elif len(group) == len(rules) * len(AXES) and all(
            v == "clear" for v in group.values()
        ):
            status, tone = "Sans écart", "good"
        elif waiting:
            status, tone = "En cours", "neutral"
        elif "clear" in group.values():
            status, tone = "Partiel", "neutral"
        else:
            status, tone = "Non évalué", "neutral"
        detail = (
            "Calcul en cours…" if waiting else "Données insuffisantes pour conclure."
        )
        if top or blocked:
            rule, axis = target.split("/")
            message = {
                "pid.stop": "Rebond possible à l’arrêt",
                "notches.rpm": "Vibration au rythme des moteurs",
                "motors.low": "Limite de commande atteinte",
                "filters.gyro": "Retard apparent du gyroscope",
                "filters.attenuation": "Faible réduction du bruit",
                "feedforward.attack": "Écart au début du mouvement",
                "transients.relax": "Agitation à la reprise des gaz",
            }[rule]
            detail = f"{message} en {AXIS[axis]}."
        elif "clear" in group.values():
            n = len({k.split("/")[1] for k, v in group.items() if v == "clear"})
            detail = f"Aucun écart sur les contrôles réalisés ({n} axe{'s' if n > 1 else ''})."
            if tone == "neutral" and "filters.gyro" in rules:
                clear_rules = {
                    k.split("/")[0] for k, v in group.items() if v == "clear"
                }
                if clear_rules == {"filters.gyro"}:
                    detail = "Retard sans écart observé. Atténuation non évaluée."
                elif clear_rules == {"filters.attenuation"}:
                    detail = "Atténuation sans écart observé. Retard non évalué."
        if rules == ("pid.stop",) and "events" in results:
            counts = results["events"][1]
            axis = (
                target.split("/")[1]
                if top or blocked
                else max(AXES, key=lambda a: (counts[a].rebounds, counts[a].complete))
            )
            stop = counts[axis]
            if stop.complete:
                detail = f"{AXIS[axis].capitalize()} · {stop.rebounds} rebond{'s' if stop.rebounds > 1 else ''} possible{'s' if stop.rebounds > 1 else ''} sur {stop.complete} arrêt{'s' if stop.complete > 1 else ''}."
                if not (top or blocked):
                    target = (2, AXES.index(axis) + 1)
                    if stop.rebounds or tone == "neutral":
                        status, tone = "Mesuré", "blue"
            elif not (top or blocked):
                detail = "Aucun arrêt complet mesurable."
        if (
            "feedforward.attack" in rules
            and not (top or blocked)
            and "tracking" in results
        ):
            axes = results["tracking"].axes
            measured = [i for i, a in enumerate(axes) if a.metrics is not None]
            if measured:
                i = max(measured, key=lambda j: axes[j].metrics.rms)
                rms = f"{axes[i].metrics.rms:.1f}".replace(".", ",")
                detail = f"Plus grand écart moyen (RMS) en {AXIS[AXES[i]]} · {rms} °/s."
                status, tone, target = "Mesuré", "blue", (0, i + 1)
        rows.append(Finding(title, detail, status, tone, target))
    return rows
