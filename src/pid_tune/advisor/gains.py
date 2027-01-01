"""Per-axis gain decisions. Observations alone never establish an effect size."""

import json
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
from statistics import median

from ..blackbox.firmware import TRYP, advisor_supported
from ..blackbox.settings import AXES, DICTIONARY_VERSION, SESSION_READINGS
from .observations import link
from .rules import parameter

PROFILE = "acro-gains-v1"
KEYS = {
    "P": "{axis}PID.P",
    "I": "{axis}PID.I",
    "D": "{axis}PID.D",
    "D Max": "d_max.{axis}",
    "Feedforward": "ff_weight.{axis}",
}
TARGET = {
    "P": "error_rms",
    "I": "i_return",
    "D": "rebound",
    "D Max": "rebound",
    "Feedforward": "attack_error",
}
GUARDS = ("error_rms", "rebound", "d_power", "margin_percent")


def measurements(data, result, events):
    """Keep the original denominators and a representative native interval."""
    readings = {}
    limits = {}
    for item in result.evidence:
        if item.target == "radio":
            continue
        limits[item.target] = list(item.limits)
        for m in (item.primary, item.counterpart, *item.context):
            if m.key == "term_rms" or m.value is None or not len(m.ranges):
                continue
            a, b = map(int, m.ranges[m.nearest or 0])
            readings[m.key] = {
                "value": float(m.value),
                "unit": m.unit,
                "count": int(m.count),
                "eligible": int(m.eligible),
                "basis": m.basis,
                "method": item.method,
                "reference": link(data, result.axis, a, b, a, m.fields),
            }
    stops = [
        e
        for e in events
        if e.axis == result.axis
        and e.kind == "stop"
        and e.response
        and e.response.complete
    ]
    valid = [e for e in stops if e.response.margin is not None]
    if valid:
        e = min(valid, key=lambda e: e.response.margin)
        readings["margin_percent"] = {
            "value": float(e.response.margin),
            "unit": "%",
            "count": len(valid),
            "eligible": len(stops),
            "basis": "stop",
            "method": e.response.method,
            "reference": link(
                data, result.axis, *e.view, e.anchor, ("motorMargin", "setpoint[3]")
            ),
        }
    facts = {"readings": readings, "limits": limits}
    if result.contributions:
        if data.session.get("family") == TRYP:
            # F and D on the same transition are source evidence only.
            # The logged D term also depends on filtering and TPA.
            facts["d_max_stops"] = sum(
                1
                for g in result.contributions.gestures
                if g.kind == "stop" and g.d_peak and g.f_peak and g.delta * g.f_peak > 0
            )
        attacks = [g for g in result.contributions.gestures if g.kind == "attack"]
        usable = [g for g in attacks if g.hold is not None]
        if usable:
            errors = [g.hold.error for g in usable]
            center = median(errors)
            example = min(usable, key=lambda g: abs(g.hold.error - center))
            span = example.hold.span
            i = AXES.index(result.axis)
            facts["attacks"] = {
                "eligible": len(attacks),
                "count": len(usable),
                "error_dps": center,
                "margin_percent": min(g.hold.margin for g in usable),
                "lag": [
                    sum(g.delta * sign > 0 and g.hold.error > 5 for g in usable)
                    for sign in (-1, 1)
                ],
                "lead": [
                    sum(g.delta * sign > 0 and g.hold.error < -5 for g in usable)
                    for sign in (-1, 1)
                ],
                "reference": link(
                    data,
                    result.axis,
                    span.first,
                    span.stop,
                    example.span.stop - 1,
                    (f"setpoint[{i}]", f"gyroADC[{i}]", f"axisF[{i}]", "motorMargin"),
                ),
            }
    return facts


@dataclass(frozen=True)
class Trial:
    """Reviewed paired change on comparable gestures, in native metric units."""

    before: str
    after: str
    changed: tuple[str, ...]
    value: int
    deltas: dict[str, float]  # B minus A
    validation: bool


@dataclass(frozen=True)
class Calibration:
    revision: str
    configuration: str
    parameter: str
    domain: dict[str, tuple[float, float]]
    minimum_effect: float
    tolerances: dict[str, float]
    minimum: int
    maximum: int
    trials: tuple[Trial, ...]


# Reviewed rules only. Never read a calibration from a Blackbox header.
QUALIFIED: tuple[Calibration, ...] = ()


def configuration(session):
    body = [
        PROFILE,
        DICTIONARY_VERSION,
        session.get("firmware"),
        session.get("board"),
        session.get("craft"),
        {
            key: value
            for key, value in session.get("parameters", {}).items()
            if key not in SESSION_READINGS
        },
    ]
    return sha256(
        json.dumps(body, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def propose(rule: Calibration, row: dict, readings: dict, source: str) -> dict | None:
    return validated_steps(rule, row, readings, source, TARGET[row["gain"]], "gain")


def validated_steps(rule, row, readings, source, target, unit):
    """Require independent confirmation at every integer step, without interpolation."""
    current, key = row["current"], row["parameter"]
    guards = set(GUARDS) - {target}
    if (
        row.get("blocked_by")
        or not source
        or not rule.revision
        or rule.parameter != key
        or type(current) is not int
        or not 0 < rule.minimum <= current <= rule.maximum
        or not isfinite(rule.minimum_effect)
        or rule.minimum_effect <= 0
        or set(rule.tolerances) != guards
        or any(not isfinite(t) or t < 0 for t in rule.tolerances.values())
        or not {target, *GUARDS} <= rule.domain.keys()
    ):
        return None
    for name, (low, high) in rule.domain.items():
        m = readings.get(name)
        if (
            not m
            or not m["reference"]
            or not isfinite(low)
            or not isfinite(high)
            or not low <= m["value"] <= high
            or m["count"] != m["eligible"]
            or not m["count"]
        ):
            return None
    groups: dict[int, set[bool]] = {}
    seen = {source}
    rejected = set()
    for trial in rule.trials:
        v = trial.value
        if (
            trial.changed != (key,)
            or not trial.before
            or not trial.after
            or trial.before == trial.after
            or seen.intersection((trial.before, trial.after))
            or type(v) is not int
            or v == current
            or not rule.minimum <= v <= rule.maximum
            or type(trial.validation) is not bool
        ):
            return None
        seen.update((trial.before, trial.after))
        d = trial.deltas
        if (
            any(k not in d or not isfinite(d[k]) for k in (target, *guards))
            or d[target] > -rule.minimum_effect
            or any(
                d[k] * (-1 if k == "margin_percent" else 1) > rule.tolerances[k]
                for k in guards
            )
        ):
            rejected.add(v)
        groups.setdefault(v, set()).add(trial.validation)
    ticks = sorted(
        v for v, parts in groups.items() if len(parts) == 2 and v not in rejected
    )
    if not ticks or ticks[-1] - ticks[0] + 1 != len(ticks):
        return None
    low, high = ticks[0], ticks[-1]
    up = low > current
    return {
        "parameter": key,
        "axes": [row["axis"]],
        "unit": unit,
        "current": current,
        "direction": "increase" if up else "decrease",
        "lower": low,
        "upper": high,
        "delta_lower": low - current,
        "delta_upper": high - current,
        "first_trial": low if up else high,
        "calibration": rule.revision,
        "target": target,
        "minimum_effect": rule.minimum_effect,
        "tolerances": rule.tolerances,
        "confidence": "validated_in_domain",
        "evidence": [
            {
                "value": t.value,
                "before": t.before,
                "after": t.after,
                "validation": t.validation,
                "deltas": t.deltas,
            }
            for t in rule.trials
            if t.value in ticks
        ],
    }


def tryp_d_max(settings, axis, ceiling, facts):
    """Classify configured boost paths without inferring instantaneous Kd."""
    base = parameter(settings, f"{axis}PID.D").value
    gyro = settings.get("d_max_gain", {}).get("value")
    advance = settings.get("d_max_advance", {}).get("value")
    paired = facts.get("d_max_stops", 0)
    if base is None or ceiling is None:
        source = "unknown"
    elif base <= 0 or ceiling <= base:
        source = "off"
    elif gyro is None or advance is None:
        source = "unknown"
    elif gyro:
        source = "both" if advance else "gyro"
    else:
        source = "setpoint" if advance else "off"
    return {
        "source": source,
        "gyro_gain": gyro,
        "advance": advance,
        "paired_stops": paired,
        "activation_measured": False,
    }


def decisions(session, context, checks):
    config = configuration(session)
    rows = []
    for axis in AXES:
        extra = context.get(axis, {})
        facts = extra.get("gains", {})
        readings = facts.get("readings", {})
        for gain, template in KEYS.items():
            key = template.format(axis=axis)
            p = parameter(session.get("parameters", {}), key)
            term = {"Feedforward": "F", "D Max": "D"}.get(gain, gain)
            limits = facts.get("limits", {}).get(term, [])
            blockers = [
                r + "/" + axis
                for r in (
                    "notches.rpm",
                    "motors.low",
                    "filters.attenuation",
                    "filters.gyro",
                )
                if checks[r + "/" + axis]["status"]
                in ("recommended", "confirm", "blocked")
            ]
            if extra.get("peaks"):
                blockers.append("mechanical/" + axis)
            if term == "F" and checks["pid.stop/" + axis]["status"] in (
                "blocked",
                "confirm",
            ):
                blockers.append("pid.stop/" + axis)
            rules = [
                r for r in QUALIFIED if r.configuration == config and r.parameter == key
            ]
            row = {
                "calibration": rules[0].revision if len(rules) == 1 else None,
                "target": TARGET[gain],
                "axis": axis,
                "gain": gain,
                "parameter": key,
                "current": p.value
                if p.state in ("present", "zero", "disabled")
                else None,
                "state": p.state,
                "blocked_by": blockers,
                "limits": limits,
                "proposal": None,
            }
            rows.append(row)
            if gain == "D Max" and session.get("family") == TRYP:
                row["dynamic_d"] = tryp_d_max(
                    session["parameters"], axis, row["current"], facts
                )
            if not advisor_supported(session):
                reason = "unsupported_firmware"
            elif not session["capabilities"]["clock_valid"]:
                reason = "invalid_clock"
            elif not session["free_flight_ranges"]:
                reason = "no_free_flight"
            elif row["current"] is None:
                reason = "unknown_gain"
            elif not p.value or row.get("dynamic_d", {}).get("source") == "off":
                reason = "inactive"
            elif blockers:
                reason = "blocked"
            elif term not in facts.get("limits", {}) or any(
                limit.startswith("term_")
                or limit
                in (
                    "partial_term",
                    "partial_cases",
                    "unknown_i_limit",
                    "no_primary",
                    "no_counterpart",
                )
                for limit in limits
            ):
                reason = "missing_term"
            elif any(
                k not in readings or readings[k]["count"] != readings[k]["eligible"]
                for k in (*GUARDS, TARGET[gain])
            ):
                reason = "missing_guard"
            else:
                reason = "no_calibration"
                if (
                    len(rules) == 1
                    and session.get("sha256")
                    and session.get("firmware")
                ):
                    row["proposal"] = propose(
                        rules[0], row, readings, session["sha256"]
                    )
                    reason = "qualified" if row["proposal"] else "outside_domain"
            row["reason"] = reason
    return {"profile": PROFILE, "configuration": config, "rows": rows}
