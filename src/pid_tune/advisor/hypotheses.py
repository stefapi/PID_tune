"""Small, uncalibrated one-parameter alternatives. Never feed validated synthesis."""

from dataclasses import replace
from math import isfinite

import numpy as np

from ..analysis.chain import chain
from ..blackbox.firmware import TRYP, advisor_supported
from ..blackbox.settings import AXES
from .advanced import tpa_trial
from .filters import trial_domain
from .rules import parameter


def positive(readings, key):
    m = readings.get(key, {})
    v = m.get("value")
    return (
        m.get("count", 0) > 0 and isinstance(v, (float, int)) and isfinite(v) and v > 0
    )


def attach(row, axes, delta, reason, **evidence):
    current = row["current"]
    if not delta or current + delta <= 0:
        return
    row["hypothesis"] = {
        "confidence": "low",
        "parameter": row["parameter"],
        "axes": list(axes),
        "current": current,
        "value": current + delta,
        "delta": delta,
        "unit": "Hz" if "stage" in row else "gain",
        "reason": reason,
        "evidence": evidence,
    }

    if "gain" in row:
        # The inner endpoint is always one integer tick from the recorded value.
        lo, hi = sorted((current + (1 if delta > 0 else -1), current + delta))
        row["hypothesis"].update(lower=lo, upper=hi)


def feedforward(row, facts, checks, step):
    axis = row["axis"]
    data = facts.get("readings", {})
    attacks = facts.get("attacks")
    if (
        not attacks
        or not positive(data, "f_peak")
        or facts.get("limits", {}).get("F") != []
        or checks.get(f"feedforward.attack/{axis}", {}).get("status")
        not in ("confirm", "blocked")
        or attacks["count"] * 2 < attacks["eligible"]
        or not isfinite(attacks["error_dps"])
        or not isfinite(attacks["margin_percent"])
        or attacks["margin_percent"] <= 0
    ):
        return
    lag = attacks["error_dps"] > 5
    support = attacks["lag" if lag else "lead"]
    if min(support) < 2 or sum(support) * 4 < 3 * attacks["count"]:
        return
    if lag:
        # A normal response delay, saturation or an unresolved stop cannot justify a rise.
        if (
            row["reason"] != "no_calibration"
            or row["blocked_by"]
            or checks[f"feedforward.attack/{axis}"]["status"] != "confirm"
            or row["current"] + step > 200
            or attacks["margin_percent"] < 10
            or checks[f"pid.stop/{axis}"]["status"] != "clear"
            or checks[f"motors.low/{axis}"]["status"] != "clear"
            or not positive(data, "margin_percent")
            or data["margin_percent"]["value"] < 10
            or data["margin_percent"]["count"] != data["margin_percent"]["eligible"]
        ):
            return
    elif attacks["error_dps"] >= -5:
        return
    attach(
        row,
        [axis],
        step if lag else -step,
        "ff_lag" if lag else "ff_lead",
        support=sum(support),
        **attacks,
    )


def suggest(session, context, plan):
    advanced = plan.get("advanced", {})
    advanced.pop("hypothesis", None)
    for row in (*plan["gains"]["rows"], *plan["filters"]["stages"]):
        row.pop("hypothesis", None)
    if (
        not advisor_supported(session)
        or not session.get("capabilities", {}).get("clock_valid")
        or not session.get("free_flight_ranges")
        or plan["synthesis"]["conflicts"]
    ):
        return
    if session.get("family") == TRYP:
        # Only the reviewed 8 kHz / 500 Hz simulator profile is eligible.
        params = session["parameters"]
        if any(
            params.get(k, {}).get("value") != v
            for k, v in (
                ("looptime", 125),
                ("pid_process_denom", 1),
                ("blackbox_high_resolution", 0),
            )
        ) or any(p["state"] in {"invalid", "ambiguous"} for p in params.values()):
            return
    if (
        advanced.get("rows")
        and not advanced.get("reason")
        and (trial := tpa_trial(session, advanced["rows"]))
    ):
        advanced["hypothesis"] = trial
    checks = plan["checks"]
    peaks = [
        (axis, p)
        for axis in AXES
        for p in context.get(axis, {}).get("peaks", [])
        if isfinite(p["frequency_hz"]) and p["frequency_hz"] > 0
    ]
    for row in plan["gains"]["rows"]:
        gain, axis, current = row["gain"], row["axis"], row["current"]
        if (
            row["proposal"]
            or row["reason"] not in ("blocked", "missing_guard", "no_calibration")
            or row["state"] != "present"
            or type(current) is not int
            or current < 20
        ):
            continue
        facts = context.get(axis, {}).get("gains", {})
        data = facts.get("readings", {})
        step = max(1, round(current * 0.03))
        stop = checks[f"pid.stop/{axis}"]["status"]
        if gain == "P" and stop in ("confirm", "blocked") and positive(data, "rebound"):
            attach(row, [axis], -step, "rebound", rebound=data["rebound"]["value"])
        elif (
            gain == "I"
            and checks[f"transients.relax/{axis}"]["status"] in ("confirm", "blocked")
            and positive(data, "i_delta")
            and positive(data, "i_return")
        ):
            attach(row, [axis], -step, "integral", i_delta=data["i_delta"]["value"])
        elif (
            gain in ("D", "D Max")
            and stop == "clear"
            and positive(data, "d_power")
            and any(a == axis for a, _ in peaks)
        ):
            if gain == "D":
                attach(row, [axis], -step, "noise", d_power=data["d_power"]["value"])
            else:
                if session.get("family") == TRYP:
                    dynamic = row.get("dynamic_d", {})
                    source = dynamic.get("source")
                    if (
                        source not in ("gyro", "setpoint", "both")
                        or not positive(data, "margin_percent")
                        or data["margin_percent"]["count"] < 3
                        or data["margin_percent"]["count"]
                        != data["margin_percent"]["eligible"]
                        or (source == "setpoint" and dynamic["paired_stops"] < 3)
                    ):
                        continue
                base = parameter(session["parameters"], f"{axis}PID.D")
                if (
                    base.state != "present"
                    or not base.value
                    or current > 250
                    or current <= base.value + 1
                    or not positive(data, "d_peak")
                    or data["d_peak"]["count"] < 3
                    or data["d_peak"]["count"] != data["d_peak"]["eligible"]
                    or facts.get("limits", {}).get("D") not in ([], ["filter_delay"])
                ):
                    continue
                attach(
                    row,
                    [axis],
                    -min(step, current - base.value - 1),
                    "dynamic_noise",
                    base=base.value,
                    d_power=data["d_power"]["value"],
                    d_peak=data["d_peak"]["value"],
                    count=data["d_peak"]["count"],
                )
        elif gain == "Feedforward":
            feedforward(row, facts, checks, step)
    if peaks:
        stages = {s.key: s for s in chain(session).stages}
        for row in plan["filters"]["stages"]:
            stage = stages.get(row["stage"])
            if stage and not row["proposal"]:
                filter_trial(session, context, row, stage, peaks)


def filter_trial(session, context, row, stage, peaks):
    """Intersect the attenuation objectives of all eligible peaks on a shared PT."""
    dynamic = row["reason"] == "dynamic"
    domain = trial_domain(session, stage, row)
    if not domain:
        return
    stage, lower, delay = domain
    current = stage.cutoff
    is_d = stage.key.startswith("dterm")
    eligible = [
        (a, p)
        for a, p in peaks
        if p["frequency_hz"] < stage.rate / 2
        and isfinite(p["prominence_db"])
        and p["prominence_db"] > 0
        and (
            not is_d
            or positive(context[a].get("gains", {}).get("readings", {}), "d_power")
        )
        and (
            not dynamic
            or (
                p.get("min_throttle_percent") is not None
                and 70 <= p["min_throttle_percent"] <= 100
                and p.get("classes", 0) >= 2
            )
        )
    ]
    if not eligible:
        return
    eligible.sort(key=lambda pair: pair[1]["prominence_db"], reverse=True)
    hz = np.array([p["frequency_hz"] for _, p in eligible])
    baseline = stage.transfer(hz)

    def gain(cutoff):
        return 20 * np.log10(abs(baseline / replace(stage, cutoff=cutoff).transfer(hz)))

    attenuation = gain(lower)
    # Each retained tick must preserve at least half the simulated reduction
    # at every peak. Avoid displaying a change rounded to 0.00 dB.
    threshold = np.maximum(0.01, attenuation / 2)
    if np.any(attenuation < threshold):
        return
    left, right = lower, current - 1
    while left < right:
        mid = (left + right + 1) // 2
        if np.all(gain(mid) >= threshold):
            left = mid
        else:
            right = mid - 1
    upper = left
    modest = gain(upper)
    axis, peak = eligible[0]
    attach(
        row,
        AXES,
        lower - current,
        "dynamic_max" if dynamic else "filter_noise",
        axis=axis,
        frequency_hz=peak["frequency_hz"],
        attenuation_db=float(attenuation[0]),
        delay_ms=delay * (current - lower) / lower,
        upper_delay_ms=delay * (current - upper) / upper,
        minimum_hz=row.get("minimum"),
        peaks=[
            {
                "axis": a,
                "frequency_hz": p["frequency_hz"],
                "reference": p.get("reference"),
                "min_throttle_percent": p.get("min_throttle_percent"),
                "lower_attenuation_db": float(attenuation[i]),
                "upper_attenuation_db": float(modest[i]),
            }
            for i, (a, p) in enumerate(eligible)
        ],
    )
    row["hypothesis"].update(lower=lower, upper=upper)
