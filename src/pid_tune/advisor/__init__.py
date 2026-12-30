"""Offline inspection of free-flight ranges in one session or selection."""

import hashlib
import json
from dataclasses import asdict

from pid_tune import i18n

from ..analysis import diagnostics, events, witness_ranking
from ..analysis.explorer import Traces
from ..analysis.navigation import Selection
from ..analysis.tracking import tracking
from ..blackbox.firmware import advisor_supported
from ..blackbox.settings import AXES, DICTIONARY_VERSION
from ..storage.annotations import Identity, history
from ..storage.profiles import rpm_view
from . import advanced, effort, filters, gains, hypotheses, plan, robustness, synthesis
from . import observations as obs
from .controls import STOP_RULES, passages
from .rules import FIRMWARE, PROFILE, RULES, Observation, evaluate


def snapshot(cache, s, cancelled, publish=None, context=None, supplementary=True):
    timeline = events.analyze_session(cache, s, cancelled)
    records = history(cache, s)
    blocked = {key for key, versions in records.items() if versions[0].blocked}

    def eligible(method, e):
        return Identity.of(method, e) not in blocked

    items = [e for e in timeline.events if eligible(timeline.method, e)]
    if publish:
        publish("events", (timeline, items))
    report = diagnostics.analyze_session(
        cache, s, cancelled, timeline=timeline, eligible=eligible
    )
    if publish:
        publish("diagnostics", report)
    cards = {
        (c.axis, c.rule): c
        for c in report.cards
        if c.family in ("mechanical", "throttle")
    }
    # Other channels are resolved from the catalogue when constructing links.
    fields = [f"axisI[{i}]" for i in range(3)]
    if context is not None:
        fields.extend(advanced.fields(s))
        fields.extend(("motorMin", "motorMax"))
    data = Traces(cache / s["arrow"], s, fields)
    reference = Selection(
        int(data.x[0]), int(data.x[-1]) + 1, (), 0, "Advisor", ("gyroADC[0]",)
    ).encode(data)
    analysis = tracking(cache, s, reference, cancelled=cancelled)
    if publish:
        publish("tracking", analysis)
        if not advisor_supported(s):
            return {}, 0, {}, {}
    if context is not None:
        context["advanced"] = advanced.analyze(data, analysis, items, cancelled)
        if supplementary:
            excluded_stops = {
                (e.axis, e.anchor)
                for e in timeline.events
                if e.kind == "stop" and not eligible(timeline.method, e)
            }
            context["effort"] = effort.assess(data, excluded_stops, cancelled)
            context["peak"] = robustness.strongest(data, cancelled)
    facts = {}
    for result in analysis.axes:
        axis = result.axis
        spec = report.spectra.get(axis)
        if context is not None:
            extra = {"gains": gains.measurements(data, result, items)}
            contribution = result.contributions
            if (
                contribution
                and contribution.band_power is not None
                and contribution.band_spans
            ):
                span = contribution.band_spans[0]
                extra["d_power"] = {
                    "value": contribution.band_power,
                    "windows": contribution.windows,
                    "reference": obs.link(
                        data,
                        axis,
                        span.first,
                        span.stop,
                        span.first,
                        [f"axisD[{AXES.index(axis)}]"],
                    ),
                }
            if spec:
                extra["spectrum"] = {
                    "source": spec.source,
                    "rpm": bool(spec.conditions.poles and spec.conditions.electrical),
                    "gas": spec.gas_tested,
                    "windows": len(spec.windows.starts),
                    "resolution_hz": float(spec.windows.resolution),
                }
                # F20 is confined to a continuous Acro interval of this selection.
                a, b = max(s["free_flight_ranges"], key=lambda pair: pair[1] - pair[0])
                extra["trial_reference"] = obs.link(data, axis, a, b, a, [spec.source])
            peaks = []
            for finding in report.cards:
                if finding.axis == axis and finding.family == "mechanical" and spec:
                    proof = finding.proofs[0]
                    gas = data.values.get("setpoint[3]")
                    throttle = None
                    if gas is not None and s["capabilities"].get("mixer_throttle"):
                        window = gas[proof.first : proof.stop]
                        if window.size and 0 <= window.min() <= window.max() <= 100:
                            throttle = float(window.min())
                    peaks.append(
                        {
                            "detail": proof.detail,
                            "min_throttle_percent": throttle,
                            "frequency_hz": float(spec.windows.frequency[proof.column]),
                            "width_hz": float(proof.width_hz),
                            "prominence_db": float(proof.magnitude),
                            "classes": int(finding.count),
                            "eligible": int(finding.eligible),
                            "motor": proof.motor,
                            "source": spec.source,
                            "rule": finding.rule,
                            "reference": obs.link(
                                data,
                                axis,
                                proof.first,
                                proof.stop,
                                proof.anchor,
                                [spec.source, proof.motor, "setpoint[3]"],
                            ),
                        }
                    )
            extra["peaks"] = peaks
            context[axis] = extra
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
    return (
        facts,
        len(timeline.events) - len(items),
        *passages(cache, data, items, cancelled),
    )


def analyze_session(cache, session, objective=None):
    report, _ = inspect_session(cache, session, objective=objective)
    return report


def inspect_session(
    cache,
    session,
    cancelled=lambda: False,
    *,
    objective=None,
    publish=None,
    frames=None,
):
    if objective not in (None, "preserve", "progressive", "responsive"):
        raise ValueError(i18n.text("Unknown objective"))
    session = rpm_view(cache, session)
    if frames is not None:
        first, stop = frames
        if (
            type(first) is not int
            or type(stop) is not int
            or not 0 <= first < stop <= session["frames"]
        ):
            raise ValueError(i18n.text("Advisor range outside session"))
        ranges = [
            [max(a, first), min(b, stop)]
            for a, b in session["free_flight_ranges"]
            if max(a, first) < min(b, stop)
        ]
        session = dict(session, free_flight_ranges=ranges)
    report, stops, peak = _inspect(
        cache, session, cancelled, objective, publish, frames
    )
    if peak:

        def replay(trimmed):
            if cancelled():
                raise InterruptedError
            alternate, _, _ = _inspect(
                cache, trimmed, cancelled, objective, None, frames, supplementary=False
            )
            return alternate["plan"]

        decisions = report["plan"]
        decisions["robustness"] = robustness.evaluate(session, decisions, peak, replay)
    return report, stops


def _inspect(
    cache, session, cancelled, objective, publish, frames, *, supplementary=True
):
    context = {}
    family = session["family"]
    facts = {}
    sources = {}
    stops = {}
    excluded = None
    missing = "unsupported_firmware"
    if advisor_supported(session):
        if not session["capabilities"]["clock_valid"]:
            missing = "invalid_clock"
        elif not session["free_flight_ranges"]:
            missing = "no_free_flight"
        else:
            facts, excluded, sources, stops = snapshot(
                cache, session, cancelled, publish, context, supplementary
            )
    elif (
        publish
        and session["capabilities"]["clock_valid"]
        and session["free_flight_ranges"]
    ):
        # Legacy logs still have useful measurements outside the Advisor scope.
        snapshot(cache, session, cancelled, publish)
    cards = []
    evidence = {}
    for rule in RULES:
        for axis in ("yaw",) if rule.rule_id == "yaw.feel" else AXES:
            o = facts.get((rule.rule_id, axis), Observation(missing=missing))
            card = evaluate(rule, axis, family, session["parameters"], o, objective)
            entry = asdict(card)
            prefix = f"{rule.rule_id}/{axis}/"
            ids = [k for k in sources if k.startswith(prefix)]
            if ids:
                ids.sort(key=lambda k: sources[k]["reference"] != o.proofs[0].reference)
                if (
                    len(ids) != card.eligible
                    or sources[ids[0]]["reference"] != o.proofs[0].reference
                ):
                    raise ValueError(i18n.text("Incoherent representative passage"))
            entry["passage_ids"] = ids
            entry["witness_status"] = (
                "no_source" if rule.rule_id in STOP_RULES else "not_applicable"
            )
            if ids:
                entry["witness_status"] = sources[ids[0]]["witness_status"]
                if entry["witness_status"] == "matched":
                    entry["limits"] = o.limits + ("local_exploratory_matches",)
            cards.append(entry)
            for key, p in zip(card.evidence_ids, o.proofs, strict=True):
                evidence[key] = asdict(p)
            if session.get("rpm_origin") and (rule.rule_id == "notches.rpm" or ids):
                entry["rpm_context"] = {
                    "poles": session["rpm_poles"],
                    "source": session["rpm_origin"],
                }
            payload = [
                PROFILE,
                session.get("sha256"),
                session.get("offset"),
                DICTIONARY_VERSION,
                witness_ranking.PROFILE,
                entry,
                [evidence[k] for k in card.evidence_ids],
                [sources[k] for k in ids],
            ]
            if frames is not None:
                payload.append(frames)
            entry["revision"] = hashlib.sha256(
                json.dumps(payload, sort_keys=True, allow_nan=False).encode()
            ).hexdigest()
    advanced_rows = context.pop("advanced", [])
    review = context.pop("effort", {})
    peak = context.pop("peak", None)
    decisions = plan.build(cards, sources, context)
    decisions["effort"] = review
    decisions["filters"] = filters.analyze(session, context)
    decisions["advanced"] = {
        "profile": advanced.PROFILE,
        "reason": decisions["filters"]["reason"],
        "rows": advanced_rows,
    }
    decisions["gains"] = gains.decisions(session, context, decisions["checks"])
    filters.qualify(session, context, decisions)
    decisions["synthesis"] = synthesis.build(decisions)
    hypotheses.suggest(session, context, decisions)
    return (
        {
            "profile": PROFILE,
            "firmware_scope": family if advisor_supported(session) else FIRMWARE,
            "dictionary": DICTIONARY_VERSION,
            "mode": "free_acro",
            "objective": objective,
            "excluded_events": excluded,
            "rules": [asdict(r) for r in RULES],
            "cards": cards,
            "frames": frames,
            "context": context,
            "plan": decisions,
            "evidence": evidence,
            "passages": sources,
            "witness_profile": witness_ranking.PROFILE,
        },
        stops,
        peak,
    )
