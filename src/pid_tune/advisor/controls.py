"""Local blind matches for the stop rules. Outcomes are joined after ranking."""

from ..analysis import events, witness_ranking
from ..analysis.witnesses import load
from ..blackbox.settings import AXES
from ..storage.annotations import Identity, pair_exclusions
from .observations import stop_cases, stop_hit, stop_proofs

STOP_RULES = ("pid.stop", "motors.low")


def passage_id(rule, key):
    return f"{rule}/{key.axis}/{key.anchor}"


def passages(cache, data, items, cancelled):
    if not any(e.kind == "stop" and e.response and e.response.complete for e in items):
        return {}, {}
    pool = load(cache, data.session, cancelled)
    stops = {s.identity: s for s in pool.stops if not s.blocked}
    rankings = {}
    result = {}
    for rule in STOP_RULES:
        motor = rule == "motors.low"
        for axis in AXES:
            cases = {
                Identity.of(events.PROFILE, e): e
                for e in stop_cases(axis, items, motor)
            }
            for key, event in cases.items():
                if cancelled():
                    raise InterruptedError
                origin = stops.get(key)
                if origin and key not in rankings:
                    rankings[key] = witness_ranking.rank(
                        origin, [pool], excluded=pair_exclusions(cache, origin)
                    ).visible
                matches = rankings.get(key, ())
                hit = stop_hit(event, motor)
                witnesses = []
                for position, match in enumerate(matches, 1):
                    candidate = match.comparison.candidate.identity
                    other = cases.get(candidate)
                    if other is None or other.response.method != event.response.method:
                        continue
                    witnesses.append(
                        {
                            "passage_id": passage_id(rule, candidate),
                            "rank": position,
                            "distance": float(match.distance),
                            "counterexample": hit and not stop_hit(other, motor),
                        }
                    )
                proofs = stop_proofs(data, event, motor)
                result[passage_id(rule, key)] = {
                    "anchor": key.anchor,
                    "at_us": key.at_us,
                    "hit": hit,
                    "reference": proofs[0].reference,
                    "method": proofs[0].method,
                    "measures": [
                        {"key": p.key, "value": p.value, "unit": p.unit} for p in proofs
                    ],
                    "witnesses": witnesses,
                    "witness_status": "matched"
                    if witnesses
                    else "source_unavailable"
                    if not origin
                    else "no_qualified_response"
                    if matches
                    else "no_eligible_input",
                }
    return result, {(key.axis, key.anchor): s for key, s in stops.items()}
