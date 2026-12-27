"""Freeze an inspection before B is selected. Report observations, never causation."""

import hashlib
import json
from copy import deepcopy
from dataclasses import asdict

from ..analysis import configuration, multiflight, witness_ranking, witnesses
from ..blackbox.settings import AXES, DICTIONARY_VERSION
from ..storage.annotations import excluded_endpoints, history, pair_exclusions
from ..storage.cache import CACHE_VERSION
from ..storage.profiles import Flight, Hardware
from . import gains, inspect_session, synthesis
from .controls import STOP_RULES, passage_id
from .rules import PROFILE, RULES, Rule

METHOD = "acro-check-v2"
RULE = {r.rule_id: r for r in RULES}
GAIN_RULES = {
    "gain." + name: Rule(
        "gain." + name,
        "mixed",
        (template,),
        gains.TARGET[name],
        "margin_percent",
        "Comparer des gestes Acro similaires sur le même appareil.",
        "Vérifier la baisse de la cible et la plage de gain figée sur A.",
        "Un changement de régime peut modifier le résultat.",
        "Mesurer la variation réellement enregistrée.",
        "Surveiller rebond, suivi, puissance D et marge moteur.",
    )
    for name, template in gains.KEYS.items()
}
RULE.update(GAIN_RULES)
HIGHER = {"coherence", "margin_percent", "attenuation_db"}
NEUTRAL = {"width_hz", "frequency"}
# No measurement tolerance has been qualified on the project corpus.
TOLERANCES: dict[str, float] = {}


def version(rule):
    return [
        METHOD,
        synthesis.PROFILE,
        gains.PROFILE,
        [r.revision for r in gains.QUALIFIED],
        PROFILE,
        asdict(rule) | {"parameters": list(rule.parameters)},
        dict(TOLERANCES),
        DICTIONARY_VERSION,
        CACHE_VERSION,
        configuration.PROFILE,
        multiflight.PROFILE,
        witness_ranking.PROFILE,
    ]


def signature(cache, flight):
    s = flight.log
    blocked = sorted(
        (k.method, k.kind, k.axis, k.anchor, k.at_us, k.direction)
        for k, v in history(cache, s).items()
        if v[0].blocked
    )
    context = [
        flight.uid,
        flight.revision,
        flight.poles,
        s.get("firmware"),
        s.get("free_flight_ranges"),
        s.get("measured_hz"),
        s.get("parameters"),
        blocked,
        excluded_endpoints(cache, s),
    ]
    return hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()


def frozen_flight(side):
    h = side["hardware"]
    return Flight(
        tuple(side["key"]),
        side["log"],
        side["uid"],
        Hardware(**h) if h else None,
        side["correction"],
        side["revision"],
    )


def snapshot(cache, f, criteria, cancelled):
    rule = RULE[criteria["rule"]]
    axis = criteria["axis"]
    initial = signature(cache, f)
    report, stops = inspect_session(
        cache, f.log, cancelled, objective=criteria["objective"]
    )
    proposal = None
    if rule.rule_id in GAIN_RULES:
        readings = report["context"].get(axis, {}).get("gains", {}).get("readings", {})
        target = readings.get(rule.target_metric, {})
        proofs = [
            dict(readings[k], key=k)
            for k in dict.fromkeys((rule.target_metric, *gains.GUARDS))
            if k in readings
        ]
        card = {
            "rule_id": rule.rule_id,
            "rule_version": rule.version,
            "passage_ids": [],
            "status": "review" if target else "insufficient",
            "reason": "inspect_evidence" if target else "missing_tracking",
            "count": target.get("count", 0),
            "eligible": target.get("eligible", 0),
        }
        proposal = report["plan"]["synthesis"]["proposals"].get(criteria["parameter"])
    else:
        card = next(
            c
            for c in report["cards"]
            if c["rule_id"] == rule.rule_id and c["scope"]["axis"] == axis
        )
        proofs = [report["evidence"][k] for k in card["evidence_ids"]]
    log = {
        k: f.log.get(k)
        for k in (
            "file",
            "index",
            "craft",
            "firmware",
            "family",
            "parameters",
            "board",
            "modes",
            "nominal_hz",
            "measured_hz",
            "first_us",
            "last_us",
        )
    }
    side = {
        "log": log,
        "key": list(f.key),
        "uid": f.uid,
        "hardware": asdict(f.snapshot) if f.snapshot else None,
        "motors": sorted(k for k in f.log.get("fields", {}) if k.startswith("motor[")),
        "correction": f.correction,
        "revision": f.revision,
        "signature": initial,
        "card": card,
        "proofs": proofs,
        "proposal": deepcopy(proposal),
        "synthesis_profile": synthesis.PROFILE,
        "excluded": report["excluded_events"],
        "passages": {k: report["passages"][k] for k in card["passage_ids"]},
    }
    return side, stops


def freeze(
    cache,
    f,
    rule_id,
    axis,
    parameter,
    direction,
    note="",
    objective=None,
    cancelled=lambda: False,
):
    rule = RULE[rule_id]
    if (
        axis not in AXES
        or (rule_id == "yaw.feel" and axis != "yaw")
        or direction not in (-1, 1)
        or parameter not in [k.format(axis=axis) for k in rule.parameters]
    ):
        raise ValueError("Critères incompatibles avec la règle.")
    criteria = {
        "rule": rule_id,
        "axis": axis,
        "parameter": parameter,
        "direction": direction,
        "note": note.strip(),
        "objective": objective,
        "target": rule.target_metric,
        "guard": rule.guard_metric,
        "check": rule.check,
        "required": rule.required,
        "tradeoff": rule.tradeoff,
    }
    a, _ = snapshot(cache, f, criteria, cancelled)
    if rule_id in GAIN_RULES and (not a["proposal"] or direction != -1):
        raise ValueError("Aucune plage qualifiée pour ce gain et cette cible.")
    if a["card"]["status"] not in ("review", "no_deviation"):
        raise ValueError(
            "A ne fournit pas de contrôle évaluable · " + a["card"]["reason"]
        )
    return {"criteria": criteria, "version": version(rule), "a": a}


def expected(criteria, key):
    if key == criteria["target"]:
        return criteria["direction"]
    if key in NEUTRAL:
        return 0
    return 1 if key in HIGHER else -1


def indicator(key, unit, a, b, direction, compatible=True):
    delta = b - a if compatible and a is not None and b is not None else None
    tol = TOLERANCES.get(key)
    state = "indéterminé"
    if delta is not None:
        if not direction or tol is None:
            state = "descriptif"
        elif abs(delta) <= tol:
            state = "écart non discernable"
        else:
            state = "favorable" if delta * direction > 0 else "défavorable"
    return {
        "key": key,
        "unit": unit,
        "a": a,
        "b": b,
        "delta": delta,
        "direction": direction,
        "state": state,
        "tolerance": tol,
    }


def summarize(data):
    a, b, c = data["a"], data["b"], data["criteria"]
    diffs = list(configuration.compare(frozen_flight(a), frozen_flight(b)))
    changed = [d.key for d in diffs if d.status == "changed" and d.group != "session"]
    setting = next((d for d in diffs if d.key == c["parameter"]), None)
    observed = (
        [setting.a.value, setting.b.value]
        if setting and setting.status in ("same", "changed")
        else None
    )
    blocks = []
    planned = a.get("proposal")
    trial = None
    if planned:
        x, y = observed or (None, None)
        state = "unverified"
        delta = None
        if x == planned["current"] and type(y) is int:
            delta = y - x
            state = (
                "unchanged"
                if not delta
                else "inside"
                if planned["lower"] <= y <= planned["upper"]
                else "outside"
            )
        trial = {"state": state, "delta": delta}
        if state != "inside":
            blocks.append("Essai hors plage ou non vérifié")
    if not a["uid"] or a["uid"] != b["uid"]:
        blocks.append("Machine différente ou non confirmée")
    if not a["log"]["firmware"] or a["log"]["firmware"] != b["log"]["firmware"]:
        blocks.append("Firmware différent ou inconnu")
    if c["parameter"] not in changed:
        blocks.append("Modification du réglage non vérifiée")
    if set(changed) - {c["parameter"]}:
        blocks.append("Autres changements observés")
    if not data.get("common"):
        blocks.append("Conditions communes non établies")
    if data.get("match", {}).get("plateau"):
        blocks.append("Pic plafonné · durée ambiguë")
    if c["rule"] in STOP_RULES and not data.get("match"):
        blocks.append("Aucun arrêt témoin qualifié")
    if any(s["card"]["status"] == "insufficient" for s in (a, b)):
        blocks.append("Contrôle insuffisamment documenté")
    if c["rule"] not in STOP_RULES:
        blocks.append("Preuves représentatives sans appariement individuel")
    values = [{p["key"]: p for p in side["proofs"]} for side in (a, b)]
    rows = []
    for key in dict.fromkeys([c["target"], c["guard"], *values[0], *values[1]]):
        x, y = (v.get(key, {}) for v in values)
        direction = expected(c, key)
        compatible = x.get("method") == y.get("method") and x.get("unit") == y.get(
            "unit"
        )
        if c["rule"] == "motors.low" and a["motors"] != b["motors"]:
            compatible = False
            blocks.append("Groupes de moteurs différents")
        if x and y and not compatible:
            blocks.append("Méthodes ou unités incompatibles")
        rows.append(
            indicator(
                key,
                x.get("unit") or y.get("unit", ""),
                x.get("value"),
                y.get("value"),
                direction,
                compatible,
            )
        )
        if planned:
            row = rows[-1]
            change = row["delta"]
            if (
                change is None
                or any(
                    not p.get("count") or p["count"] != p["eligible"] for p in (x, y)
                )
                or x.get("basis") != y.get("basis")
            ):
                row.update(state="indéterminé", delta=None)
                blocks.append("Mesures incomplètes ou non comparables")
            elif key == c["target"]:
                minimum = planned["minimum_effect"]
                row["state"] = (
                    "cible atteinte" if -change >= minimum else "cible non atteinte"
                )
            elif key in planned["tolerances"]:
                tol = planned["tolerances"][key]
                row.update(
                    tolerance=tol,
                    state="défavorable"
                    if change * direction < -tol
                    else "dans la tolérance"
                    if abs(change) <= tol
                    else "favorable",
                )
    rows.extend(data.get("secondary", []))
    if any(r["tolerance"] is None for r in rows if r["direction"]):
        blocks.append("Tolérance non qualifiée")

    def trend(r):
        delta = r["delta"] or 0
        if abs(delta) <= (r["tolerance"] or 0):
            return 0
        return delta * r["direction"]

    improved = rows[0]["state"] == "cible atteinte" if planned else trend(rows[0]) > 0
    tradeoff = improved and any(trend(r) < 0 for r in rows[1:])
    return {
        "trial": trial,
        "observed": observed,
        "changed": changed,
        "blocks": list(dict.fromkeys(blocks)),
        "rows": rows,
        "tradeoff": tradeoff,
    }


def match_stop(cache, data, fa, fb, stops, cancelled):
    a, b, c = data["a"], data["b"], data["criteria"]
    if not a["uid"] or a["uid"] != b["uid"] or not a["card"]["passage_ids"]:
        return
    passage = a["passages"][a["card"]["passage_ids"][0]]
    pool = witnesses.load(cache, fa.log, cancelled)
    origin = next(
        (
            s
            for s in pool.stops
            if s.identity.axis == c["axis"] and s.identity.anchor == passage["anchor"]
        ),
        None,
    )
    if not origin:
        return
    pool_b = witnesses.Pool(fb.log, tuple(stops.values()))
    ranked = witness_ranking.rank(
        origin, [pool_b], confirmed={fb.key}, excluded=pair_exclusions(cache, origin)
    )
    data["refused"] = len(ranked.refused)
    for i, m in enumerate(ranked.visible, 1):
        stop = m.comparison.candidate
        p = b["passages"].get(passage_id(c["rule"], stop.identity))
        if p and p["method"] == passage["method"]:
            data["match"] = {
                "rank": i,
                "distance": float(m.distance),
                "anchors": [passage["anchor"], p["anchor"]],
                "plateau": origin.plateau or stop.plateau,
            }
            b["proofs"] = [
                v | {"method": p["method"], "reference": p["reference"]}
                for v in p["measures"]
            ]
            break


def evaluate(cache, original, fa, fb, cancelled=lambda: False):
    if fa.key == fb.key or list(fa.key) != original["a"]["key"]:
        raise ValueError(
            "Choisir deux sessions distinctes avec la référence d’origine."
        )
    c = original["criteria"]
    rule = RULE[c["rule"]]
    if (rule.target_metric, rule.guard_metric) != (c["target"], c["guard"]):
        raise ValueError("Les critères ont changé. Créer une nouvelle fiche.")
    a = original["a"]
    if original["version"] != version(rule) or a["signature"] != signature(cache, fa):
        raise ValueError("A est obsolète. Réévaluer A avant de choisir B.")
    b, stops = snapshot(cache, fb, c, cancelled)
    b.pop("proposal", None)
    data = {"a": a, "b": b, "criteria": c, "version": version(rule)}
    if c["rule"] in STOP_RULES:
        match_stop(cache, data, fa, fb, stops, cancelled)
    picks = [
        multiflight.Selection(f.log, 0, f.log["last_us"] - f.log["first_us"] + 1)
        for f in (fa, fb)
    ]
    try:
        comp = multiflight.compare(
            cache, picks, AXES.index(c["axis"]), cancelled=cancelled
        )
    except ValueError as exc:
        data["refusal"] = str(exc)
    else:
        data["common"] = {
            "gas": list(comp.gas),
            "band": [float(comp.edges[0]), float(comp.edges[-1])],
            "windows": [[r.windows, r.excluded] for r in comp.results],
        }
        x, y = comp.results
        data["secondary"] = [
            indicator("tracking", "deg/s", x.metrics.rms, y.metrics.rms, -1),
            indicator("gyro", "deg/s", x.band_rms, y.band_rms, -1),
        ]
    data["summary"] = summarize(data)
    return data
