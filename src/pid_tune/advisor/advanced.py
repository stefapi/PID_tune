"""Exploratory Acro checks for throttle, integral control, motor speed and RC."""

import re
from math import isfinite

import numpy as np

from pid_tune import i18n

from ..analysis.chain import chain
from ..analysis.configuration import read
from ..analysis.timeline import intervals
from ..blackbox.firmware import advisor_supported
from ..blackbox.settings import AXES, SETTINGS
from . import tpa
from .observations import link, tracking_input

PROFILE = "acro-advanced-v1"
GAS = "setpoint[3]"
KEYS = {
    "tpa": ("tpa_rate", "tpa_breakpoint", "tpa_mode", "throttle_boost"),
    "low_tpa": (
        "tpa_low_rate",
        "tpa_low_breakpoint",
        "tpa_low_always",
        "tpa_breakpoint",
        "tpa_mode",
        "throttle_boost",
    ),
    "gravity": ("anti_gravity_gain", "anti_gravity_cutoff_hz", "anti_gravity_p_gain"),
    "relax": ("iterm_relax", "iterm_relax_type", "iterm_relax_cutoff"),
    "idle": (
        "dyn_idle_min_rpm",
        "dyn_idle_p_gain",
        "dyn_idle_i_gain",
        "dyn_idle_d_gain",
        "dyn_idle_max_increase",
        "dshot_bidir",
        "motor_poles",
    ),
    "radio": (
        "rc_smoothing",
        "rc_smoothing_setpoint_cutoff",
        "rc_smoothing_throttle_cutoff",
        "rc_smoothing_active_cutoffs_ff_sp_thr",
        "rc_smoothing_rx_smoothed",
        "rc_smoothing_auto_factor",
        "rc_smoothing_auto_factor_throttle",
        "rates_type",
        "rc_rates",
        "rates",
        "rc_expo",
        "rate_limits",
    ),
}


def fields(s):
    return [
        GAS,
        tpa.MARGIN,
        *tpa.COMMANDS,
        *(f"gyroADC[{i}]" for i in range(3)),
        *(f"axisD[{i}]" for i in range(3)),
        *(k for k in s["capabilities"]["conversions"] if k.startswith("motorHz[")),
    ]


def tpa_model(rate, breakpoint, gas, *, low=False):
    """Nominal classic branch only. Low TPA can latch off before a log starts."""
    if not (
        type(rate) is int
        and type(breakpoint) is int
        and isfinite(gas)
        and 0 <= gas <= 100
        and 1000 <= breakpoint <= 2000
        and (-100 if low else 0) <= rate <= 100
    ):
        raise ValueError(i18n.text("TPA out of range"))
    threshold = (breakpoint - 1000) / 10
    if low:
        if threshold <= 1:
            return 1.0
        fraction = max(0, threshold - gas) / threshold
    else:
        threshold = min(threshold, 99)
        fraction = max(0, gas - threshold) / (100 - threshold)
    return 1 - rate * fraction / 100


def tpa_interval(breakpoint, gas, target, tolerance, *, low=False):
    """Integer attenuation rates only. A flat branch cannot identify the rate."""
    if not 0 <= target <= 100 or not 0 <= tolerance <= 100:
        raise ValueError(i18n.text("Invalid TPA objective"))
    if tpa_model(100, breakpoint, gas, low=low) == 1:
        return None
    rates = [
        r
        for r in range(101)
        if abs(100 * (1 - tpa_model(r, breakpoint, gas, low=low)) - target)
        <= tolerance + 1e-10
    ]
    return (rates[0], rates[-1]) if rates else None


def settings(s):
    names = {k for group in KEYS.values() for k in group}
    return {k: read(s, k, SETTINGS[k]).value for k in sorted(names)}


def windows(data, mask, minimum_ms):
    """Contiguous native intervals, never bridge a gap or a regime change."""
    for left, right in data.session["free_flight_ranges"]:
        for i, j in intervals(mask[left:right]):
            a, b = left + i, left + j
            if b - a > 1 and data.time[b - 1] - data.time[a] >= minimum_ms * 1000:
                yield a, b


def throttle_bands(data, axis, gas, threshold):
    d = f"axisD[{AXES.index(axis)}]"
    if d not in data.values or data.session["fields"][d]["unit"] != "raw":
        return []
    term = data.values[d]
    valid = (gas >= 0) & (gas <= 100) & np.isfinite(term)
    bands = []
    for name, side in (("below", gas < threshold), ("above", gas > threshold)):
        runs = list(windows(data, valid & side, 100))
        if not runs:
            continue
        a, b = max(runs, key=lambda r: r[1] - r[0])
        count = sum(j - i for i, j in runs)
        energy = sum(float(np.sum(np.square(term[i:j], dtype=float))) for i, j in runs)
        bands.append(
            {
                "key": name,
                "value": (energy / count) ** 0.5,
                "unit": "raw",
                "count": len(runs),
                "samples": count,
                "reference": link(data, axis, a, b, a, [GAS, d]),
            }
        )
    return bands


def idle(data, gas, values):
    s = data.session
    motors = sorted(k for k in s["fields"] if re.fullmatch(r"motor\[\d+\]", k))
    names = ["motorHz" + m[5:] for m in motors]
    if (
        values["dshot_bidir"] != 1
        or not names
        or any(
            k not in data.values
            or s["fields"].get(k.replace("motorHz", "eRPM"), {}).get("unit")
            != "raw_eRPM"
            for k in names
        )
    ):
        return []
    poles = s.get("rpm_poles") or values["motor_poles"]
    if type(poles) is not int or not 2 <= poles <= 254 or poles % 2:
        return []
    rpm = np.minimum.reduce([data.values[k] for k in names]) * 60
    valid = (gas >= 0) & (gas <= 5)
    for k in names:
        valid &= (data.values[k] > 0) & (data.values[k] <= 1_200_000 / (30 * poles))
    runs = list(windows(data, valid, 50))
    if not runs:
        return []
    samples = np.concatenate([rpm[a:b] for a, b in runs])
    p05 = float(np.percentile(samples, 5))
    a, b = min(runs, key=lambda r: np.min(abs(rpm[slice(*r)] - p05)))
    anchor = a + int(np.argmin(abs(rpm[a:b] - p05)))
    motor = min(names, key=lambda k: data.values[k][anchor])
    ref = link(data, "roll", a, b, anchor, [GAS, motor, *names[:6]])
    return [
        {
            "key": "rpm_p05",
            "value": p05,
            "unit": "rpm",
            "count": len(runs),
            "reference": ref,
        },
        {
            "key": "below_idle",
            "value": float(100 * np.mean(samples < values["dyn_idle_min_rpm"] * 100)),
            "unit": "%",
            "count": len(samples),
            "reference": ref,
        },
    ]


def changes(data, result, events, relax):
    axis = result.axis
    index = AXES.index(axis)
    term = f"axisI[{index}]"
    if term not in data.values or data.session["fields"][term]["unit"] != "raw":
        return []
    samples = data.values[term]
    if relax:
        if not result.contributions:
            return []
        cases = [
            (g.kind, g.span.first, g.span.stop)
            for g in result.contributions.gestures
            if g.kind == "attack"
        ]
    else:
        cases = [
            ("rise" if e.direction > 0 else "fall", e.first, e.stop)
            for e in events
            if e.kind == "throttle" and not e.partial
        ]
    measures = []
    for kind in ("attack",) if relax else ("rise", "fall"):
        valid = [
            (abs(float(samples[b - 1]) - float(samples[a])), a, b)
            for k, a, b in cases
            if k == kind and b > a + 1 and np.isfinite(samples[a:b]).all()
        ]
        if not valid:
            continue
        median = float(np.median([v[0] for v in valid]))
        _, a, b = min(valid, key=lambda v: abs(v[0] - median))
        measures.append(
            {
                "key": kind,
                "value": median,
                "unit": "raw",
                "count": len(valid),
                "reference": link(
                    data,
                    axis,
                    a,
                    b,
                    a,
                    [term, GAS, f"setpoint[{index}]", f"gyroADC[{index}]"],
                ),
            }
        )
    return measures


def analyze(data, analysis, events, cancelled):
    s = data.session
    if not advisor_supported(s) or chain(s).layout is None:
        return []
    values = settings(s)
    gas = (
        data.values.get(GAS)
        if s["capabilities"].get("mixer_throttle")
        and s["fields"].get(GAS, {}).get("unit") == "%"
        else None
    )
    rows = []
    for key, names in KEYS.items():
        main = values[names[0]]
        for result in analysis.axes:
            if cancelled():
                raise InterruptedError
            axis = result.axis
            if (key == "idle" and axis != "roll") or (
                key == "gravity" and axis == "yaw"
            ):
                continue
            row = {
                "family": key,
                "axis": None if key == "idle" else axis,
                "parameters": {k: values[k] for k in names},
                "measures": [],
                "proposal": None,
                "reason": "inspect",
            }
            rows.append(row)
            if main is None:
                row["reason"] = "missing_setting"
                continue
            if main == 0 and key != "radio":
                row["reason"] = "disabled"
                continue
            if key in ("tpa", "low_tpa", "idle", "gravity") and gas is None:
                row["reason"] = "missing_gas"
                continue
            if key in ("tpa", "low_tpa"):
                low = key == "low_tpa"
                bp = values[names[1]]
                if (
                    values["tpa_mode"] not in (0, 1)
                    or bp is None
                    or not 1000 <= bp <= 2000
                    or not (-100 if low else 0) <= main <= 100
                    or (
                        low
                        and (
                            values["tpa_low_always"] is None
                            or not values["tpa_breakpoint"]
                            or bp > min(1990, values["tpa_breakpoint"])
                        )
                    )
                ):
                    row["reason"] = "invalid_setting"
                    continue
                threshold = (bp - 1000) / 10 if low else min(99, (bp - 1000) / 10)
                row["threshold_percent"] = threshold
                if low and threshold <= 1:
                    row["reason"] = "disabled"
                    continue
                row["model"] = [
                    {"gas_percent": g, "factor": tpa_model(main, bp, g, low=low)}
                    for g in range(101)
                    if (g < threshold if low else g >= threshold)
                ]
                row["measures"] = throttle_bands(data, axis, gas, threshold)
                if not any(m["value"] for m in row["measures"]):
                    row["reason"] = "missing_d"
                elif len(row["measures"]) < 2:
                    row["reason"] = "missing_regime"
                elif low and not values["tpa_low_always"]:
                    row["reason"] = "low_latch"
            elif key == "idle":
                row["target_rpm"] = main * 100
                row["poles"] = s.get("rpm_poles") or values["motor_poles"]
                row["origin"] = s.get("rpm_origin", "header")
                row["measures"] = idle(data, gas, values)
                if not row["measures"]:
                    row["reason"] = "missing_idle"
            elif key == "radio":
                obs = tracking_input(data, result, True)
                radio = next((v for v in result.evidence if v.target == "radio"), None)
                row["measures"] = [
                    {
                        "key": p.key,
                        "value": p.value,
                        "unit": p.unit,
                        "count": radio.counterpart.count
                        if radio and p.key == "error_rms"
                        else obs.count,
                        "reference": p.reference,
                    }
                    for p in obs.proofs
                ]
                if not row["measures"]:
                    row["reason"] = "missing_rc"
                elif main == 0:
                    row["reason"] = "smoothing_off"
                elif not values["rc_smoothing_active_cutoffs_ff_sp_thr"]:
                    row["reason"] = "missing_cutoffs"
            else:
                if key == "relax" and main in (1, 3) and axis == "yaw":
                    row["reason"] = "axis_excluded"
                    continue
                if (
                    key == "relax"
                    and (
                        main not in (1, 2, 3, 4)
                        or values["iterm_relax_type"] not in (0, 1)
                        or not values["iterm_relax_cutoff"]
                    )
                ) or (
                    key == "gravity"
                    and (main < 0 or not values["anti_gravity_cutoff_hz"])
                ):
                    row["reason"] = "invalid_setting"
                    continue
                row["measures"] = changes(data, result, events, key == "relax")
                if not row["measures"]:
                    row["reason"] = "missing_gesture"
    tpa.measure(data, gas, rows, values, cancelled)
    return rows


def tpa_trial(session, rows):
    """One shared trial. Do not extrapolate a yaw-only observation to roll/pitch."""
    if not advisor_supported(session) or chain(session).layout is None:
        return None
    values = settings(session)
    current = values["tpa_rate"]
    bp = values["tpa_breakpoint"]
    if (
        not current
        or not 1 <= current <= 80
        or values["tpa_mode"] not in (0, 1)
        or not bp
        or not 1000 <= bp <= 1850
    ):
        return None
    candidates = []
    for row in rows:
        if row["family"] != "tpa":
            continue
        if row.get("proposal") or any(
            row["parameters"].get(k) != values[k] for k in KEYS["tpa"]
        ):
            return None
        e = row.get("contrast")
        if (
            row["axis"] in ("roll", "pitch")
            and row["reason"] == "inspect"
            and e
            and e["pairs"] == e["valid"]
            and 3 <= e["support"] <= e["valid"]
            and e["support"] * 4 >= 3 * e["valid"]
        ):
            candidates.append(row)
    if not candidates:
        return None
    best = max(candidates, key=lambda r: r["contrast"]["support"])
    e = best["contrast"]
    gas = e["gas_percent"]
    # Bound the relative change of the remaining gain even at full throttle.
    step = min(2, (100 - current) // 20)
    return {
        "confidence": "low",
        "parameter": "tpa_rate",
        "axes": list(AXES),
        "unit": "%",
        "current": current,
        "lower": current + 1,
        "upper": current + step,
        "value": current + 1,
        "delta": 1,
        "reason": "high_throttle_oscillation",
        "evidence": {
            **e,
            "axis": best["axis"],
            "mode": values["tpa_mode"],
            "breakpoint": bp,
            "original_factor": tpa_model(current, bp, gas),
            "trial_factor": tpa_model(current + 1, bp, gas),
        },
    }
