"""Offline validation of inspection cards on one complete free-flight session."""

from dataclasses import asdict

from ..analysis import diagnostics, events
from ..analysis.explorer import Traces
from ..analysis.navigation import Selection
from ..analysis.tracking import tracking
from ..blackbox.settings import AXES, DICTIONARY_VERSION
from ..storage.annotations import Identity, history
from . import observations as obs
from .rules import FIRMWARE, PROFILE, RULES, Observation, evaluate


def snapshot(cache, s):
    timeline = events.analyze_session(cache, s)
    records = history(cache, s)
    blocked = {key for key, versions in records.items() if versions[0].blocked}

    def eligible(method, e):
        return Identity.of(method, e) not in blocked

    items = [e for e in timeline.events if eligible(timeline.method, e)]
    report = diagnostics.analyze_session(cache, s, timeline=timeline, eligible=eligible)
    cards = {
        (c.axis, c.rule): c
        for c in report.cards
        if c.family in ("mechanical", "throttle")
    }
    # Other channels are resolved from the catalogue when constructing links.
    fields = [f"axisI[{i}]" for i in range(3)]
    data = Traces(cache / s["arrow"], s, fields)
    reference = Selection(
        int(data.x[0]), int(data.x[-1]) + 1, (), 0, "Advisor", ("gyroADC[0]",)
    ).encode(data)
    analysis = tracking(cache, s, reference)
    facts = {}
    for result in analysis.axes:
        axis = result.axis
        spec = report.spectra.get(axis)
        facts["pid.stop", axis] = obs.stops(data, axis, items)
        facts["motors.low", axis] = obs.stops(data, axis, items, True)
        facts["filters.gyro", axis] = obs.gyro(data, axis, spec, "delay")
        facts["filters.attenuation", axis] = obs.gyro(data, axis, spec, "attenuation")
        facts["notches.rpm", axis] = obs.harmonic(
            data, axis, spec, cards.get((axis, "h1"))
        )
        facts["transients.relax", axis] = obs.rise(
            data, axis, cards.get((axis, "rise"))
        )
        facts["feedforward.attack", axis] = obs.tracking_input(data, result)
        if axis == "yaw":
            facts["yaw.feel", axis] = obs.tracking_input(data, result, True)
    return facts, len(timeline.events) - len(items)


def analyze_session(cache, session, objective=None):
    if objective not in (None, "preserve", "progressive", "responsive"):
        raise ValueError("Objectif inconnu")
    family = session["family"]
    facts = {}
    excluded = None
    missing = "unsupported_firmware"
    if family == FIRMWARE:
        if not session["capabilities"]["clock_valid"]:
            missing = "invalid_clock"
        elif not session["free_flight_ranges"]:
            missing = "no_free_flight"
        else:
            facts, excluded = snapshot(cache, session)
    cards = []
    evidence = {}
    for rule in RULES:
        for axis in ("yaw",) if rule.rule_id == "yaw.feel" else AXES:
            o = facts.get((rule.rule_id, axis), Observation(missing=missing))
            card = evaluate(rule, axis, family, session["parameters"], o, objective)
            cards.append(asdict(card))
            for key, p in zip(card.evidence_ids, o.proofs, strict=True):
                evidence[key] = asdict(p)
    return {
        "profile": PROFILE,
        "firmware_scope": FIRMWARE,
        "dictionary": DICTIONARY_VERSION,
        "mode": "free_acro",
        "objective": objective,
        "excluded_events": excluded,
        "rules": [asdict(r) for r in RULES],
        "cards": cards,
        "evidence": evidence,
    }
