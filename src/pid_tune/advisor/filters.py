"""Static PT sensitivity, notch coverage and independently reviewed cutoff trials."""

from dataclasses import replace
from math import ceil, isfinite, log10, pi, sin

from pid_tune import i18n

from ..analysis.chain import PT_CORRECTION, chain
from ..analysis.trial import inlet
from ..blackbox.firmware import advisor_supported
from ..blackbox.settings import AXES
from . import gains, synthesis
from .rules import parameter

PROFILE = "acro-filters-v1"
DEFAULT_DELAY_MS = 0.1
DEFAULT_LOSS_DB = 0.5
STAGES = ("gyro_lpf1", "gyro_lpf2", "dterm_lpf1", "dterm_lpf2")


def envelope(
    stage,
    delay_ms=DEFAULT_DELAY_MS,
    loss_db=DEFAULT_LOSS_DB,
    *,
    peak_hz=None,
    reduction_db=0.0,
    advance_ms=0.0,
):
    """Integer cutoffs limiting extra DC delay and worst-case attenuation loss."""
    if (
        not stage.modeled
        or not stage.rate
        or not 32 <= stage.rate <= 100000
        or type(stage.cutoff) is not int
        or any(
            not isfinite(x) or x < 0
            for x in (delay_ms, loss_db, reduction_db, advance_ms)
        )
    ):
        raise ValueError(i18n.text("Invalid stage or budgets"))
    if reduction_db and (
        advance_ms
        or not peak_hz
        or not isfinite(peak_hz)
        or not 0 < peak_hz < stage.rate / 2
    ):
        raise ValueError(i18n.text("Incompatible objective or peak outside the band"))
    current = stage.cutoff
    order = int(stage.kind[-1])
    factor = 2 * pi * PT_CORRECTION[stage.kind]

    def delay(hz):
        return 1000 * order / (factor * hz)

    def attenuation(hz):
        # The attenuation difference for two cutoffs of the same PT cascade
        # is monotone in 1-cos(omega). Its maximum is at Nyquist.
        return 20 * order * log10(1 + 2 * stage.rate / (factor * hz))

    baseline = delay(current)
    reference = attenuation(current)
    a, b = 1, current
    while a < b:
        mid = (a + b) // 2
        if delay(mid) - baseline <= delay_ms:
            b = mid
        else:
            a = mid + 1
    lower = a
    a, b = current, min(65535, ceil(stage.rate / 2) - 1)
    while a < b:
        mid = (a + b + 1) // 2
        if reference - attenuation(mid) <= loss_db:
            a = mid
        else:
            b = mid - 1
    upper = a
    if reduction_db:
        # Exact squared magnitude at a measured frequency, same discrete PT as F20.
        shape = 4 * sin(pi * peak_hz / stage.rate) ** 2

        def at_peak(hz):
            k = factor * hz / stage.rate
            return 10 * order * log10(1 + shape * (1 + k) / k**2)

        goal = at_peak(current) + reduction_db
        if at_peak(lower) < goal:
            return None
        a, b = lower, current - 1
        while a < b:
            mid = (a + b + 1) // 2
            if at_peak(mid) >= goal:
                a = mid
            else:
                b = mid - 1
        upper = a
    elif advance_ms:
        if baseline - delay(upper) < advance_ms:
            return None
        a, b = current + 1, upper
        while a < b:
            mid = (a + b) // 2
            if baseline - delay(mid) >= advance_ms:
                b = mid
            else:
                a = mid + 1
        lower = a
    return {
        "lower": lower,
        "upper": upper,
        "delta_lower": lower - current,
        "delta_upper": upper - current,
        "extra_delay_ms": max(0.0, delay(lower) - baseline),
        "loss_db": max(0.0, reference - attenuation(upper)),
        "baseline_delay_ms": baseline,
        "nyquist_hz": stage.rate / 2,
    }


def dynamic_bounds(session, stage):
    """Only the fixed upper endpoint can be examined, never replay a dynamic LPF."""
    if stage.key not in ("gyro_lpf1", "dterm_lpf1") or stage.cutoff is not None:
        return None
    key = stage.sources[2]
    low, high = (
        parameter(session["parameters"], key + suffix) for suffix in (".min", ".max")
    )
    if (
        low.state == high.state == "present"
        and low.value < high.value
        and replace(stage, cutoff=high.value).modeled
    ):
        return low.value, high.value
    return None


def trial_domain(session, stage, row):
    """Match the live setting and bound a single exploratory decrease."""
    if (
        row.get("kind") != stage.kind
        or row.get("rate_hz") != stage.rate
        or not stage.rate
        or not 32 <= stage.rate <= 100000
    ):
        return None
    key = stage.sources[0]
    minimum = 0
    if row["reason"] == "dynamic":
        bounds = dynamic_bounds(session, stage)
        if not bounds or bounds != (row.get("minimum"), row["current"]):
            return None
        minimum, maximum = bounds
        key = stage.sources[2] + ".max"
        stage = replace(stage, cutoff=maximum)
    elif row["reason"] != "simulation_only" or not row["simulation"]:
        return None
    if not stage.modeled or stage.cutoff != row["current"] or key != row["parameter"]:
        return None
    sim = envelope(stage)
    lower = max(minimum + 1, sim["lower"], stage.cutoff - round(stage.cutoff * 0.05))
    if lower >= stage.cutoff:
        return None
    return stage, lower, sim["baseline_delay_ms"]


def stage_row(session, stage):
    row = {
        "stage": stage.key,
        "parameter": stage.sources[0],
        "kind": stage.kind,
        "setting": stage.setting,
        "current": stage.cutoff,
        "rate_hz": stage.rate,
        "simulation": None,
        "proposal": None,
        "replay": {},
    }
    if stage.enabled is False:
        reason = "disabled"
    elif not stage.rate or not 32 <= stage.rate <= 100000:
        reason = "unknown_rate"
    elif stage.enabled and stage.cutoff is None:
        reason = "dynamic"
        if bounds := dynamic_bounds(session, stage):
            row.update(
                parameter=stage.sources[2] + ".max",
                minimum=bounds[0],
                current=bounds[1],
            )
    elif not stage.modeled:
        reason = "unsupported_stage"
    else:
        reason = "simulation_only"
        row["simulation"] = envelope(stage)
        for i, axis in enumerate(AXES):
            try:
                field = inlet(session, stage, i)
            except ValueError as exc:
                row["replay"][axis] = {"field": None, "reason": str(exc)}
            else:
                row["replay"][axis] = {"field": field, "reason": None}
    row["reason"] = reason
    return row


def coverage(peak, settings, rate):
    """Compare the representative bin, never equate a match to effective rejection."""
    hz = peak["frequency_hz"]
    if peak["rule"] == "h0":
        low, high = settings.get("dyn_notch_min_hz"), settings.get("dyn_notch_max_hz")
        if settings.get("dyn_notch_count") == 0:
            return "disabled"
        if not settings.get("dyn_notch_count") or not low or not high or high < low:
            return "unknown"
        return "in_band" if low <= hz <= high else "outside_band"
    rank = int(peak["rule"][1:])
    count = settings.get("rpm_filter_harmonics")
    weights = settings.get("rpm_filter_weights") or {}
    minimum = settings.get("rpm_filter_min_hz")
    if count == 0 or settings.get("dshot_bidir") == 0:
        return "disabled"
    if not count or count > 3 or not settings.get("dshot_bidir"):
        return "unknown"
    if rank > count or weights.get(str(rank)) == 0:
        return "uncovered_rank"
    fade = settings.get("rpm_filter_fade_range_hz")
    if (
        not rate
        or fade is None
        or not 0 < weights.get(str(rank), 0) <= 100
        or not minimum
    ):
        return "unknown"
    if hz > 0.48 * rate:
        return "above_max"
    if hz < minimum:
        return "below_min"
    return "fade" if hz < minimum + fade else "configured_rank"


def analyze(session, context):
    model = chain(session)
    result = {
        "profile": PROFILE,
        "stages": [],
        "notches": [],
        "reason": None,
        "budgets": {"delay_ms": DEFAULT_DELAY_MS, "loss_db": DEFAULT_LOSS_DB},
    }
    if not advisor_supported(session) or model.layout is None:
        result["reason"] = "unsupported_firmware"
    elif not session.get("capabilities", {}).get("clock_valid"):
        result["reason"] = "invalid_clock"
    elif not session.get("free_flight_ranges"):
        result["reason"] = "no_free_flight"
    if result["reason"]:
        return result
    stages = {s.key: s for s in model.stages}
    result["stages"] = [stage_row(session, stages[k]) for k in STAGES]
    for key in ("rpm", "dyn_notch"):
        stage = stages[key]
        settings = {
            k: session["parameters"].get(k, {}).get("value") for k in stage.sources
        }
        for axis in AXES:
            extra = context.get(axis, {})
            peaks = [
                {**p, "coverage": coverage(p, settings, stage.rate)}
                for p in extra.get("peaks", [])
                if (p["rule"] == "h0") == (key == "dyn_notch")
            ]
            if peaks:
                reason = "inspect"
            elif not extra.get("spectrum"):
                reason = "no_spectrum"
            elif key == "rpm" and not extra["spectrum"]["rpm"]:
                reason = "no_telemetry"
            elif key == "dyn_notch" and not extra["spectrum"]["gas"]:
                reason = "no_throttle"
            else:
                reason = "no_track"
            result["notches"].append(
                {
                    "stage": key,
                    "axis": axis,
                    "enabled": stage.enabled,
                    "setting": stage.setting,
                    "settings": settings,
                    "reason": reason,
                    "peaks": peaks,
                    "proposal": None,
                }
            )
    return result


# Reviewed per-axis trials only. Theoretical cutoffs never populate this registry.
QUALIFIED: dict[tuple[str, str, str], gains.Calibration] = {}


def qualify(session, context, plan):
    """Require independent confirmation and guard coverage on all three axes."""
    if not QUALIFIED or not session.get("sha256") or not session.get("firmware"):
        return
    config = gains.configuration(session)
    for row in plan["filters"]["stages"]:
        key = row["parameter"]
        sim = row["simulation"]
        if not sim or row["reason"] != "simulation_only":
            continue
        candidates = []
        roles = {}
        for axis in AXES:
            rule = QUALIFIED.get((config, key, axis))
            extra = context.get(axis, {})
            if (
                not rule
                or rule.configuration != config
                or rule.parameter != key
                or not row["replay"][axis]["field"]
                or extra.get("peaks")
                or any(
                    plan["checks"].get(f"{name}/{axis}", {}).get("status") != "clear"
                    for name in (
                        "notches.rpm",
                        "motors.low",
                        "filters.attenuation",
                        "filters.gyro",
                    )
                )
            ):
                break
            # Reuse the same pair across axes only for the same step and role.
            if not consistent_roles(roles, rule.trials):
                break
            candidate = row | {"axis": axis}
            proposal = gains.validated_steps(
                rule,
                candidate,
                extra.get("gains", {}).get("readings", {}),
                session["sha256"],
                "d_power",
                "Hz",
            )
            if (
                not proposal
                or not sim["lower"]
                <= proposal["lower"]
                <= proposal["upper"]
                <= sim["upper"]
            ):
                break
            for trial in proposal["evidence"]:
                trial["axis"] = axis
            candidates.append(candidate | {"proposal": proposal, "reason": "qualified"})
        else:
            proposal, error = synthesis.merge(key, candidates, set(AXES))
            if not error:
                row.update(reason="qualified", proposal=proposal)


def consistent_roles(roles, trials):
    for trial in trials:
        role = (trial.before, trial.after, trial.value, trial.validation)
        for sha in (trial.before, trial.after):
            if roles.setdefault(sha, role) != role:
                return False
    return True
