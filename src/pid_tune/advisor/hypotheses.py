"""Small, uncalibrated one-parameter alternatives. Never feed validated synthesis."""

from dataclasses import replace
from math import isfinite, log10

import numpy as np

from ..analysis.chain import chain
from ..blackbox.settings import AXES
from .rules import FIRMWARE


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


def suggest(session, context, plan):
    if (
        session.get("family") != FIRMWARE
        or not session.get("capabilities", {}).get("clock_valid")
        or not session.get("free_flight_ranges")
        or plan["synthesis"]["conflicts"]
    ):
        return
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
        data = context.get(axis, {}).get("gains", {}).get("readings", {})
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
            gain == "D"
            and stop == "clear"
            and positive(data, "d_power")
            and any(a == axis for a, _ in peaks)
        ):
            attach(row, [axis], -step, "noise", d_power=data["d_power"]["value"])
    stages = {s.key: s for s in chain(session).stages} if peaks else {}
    for row in plan["filters"]["stages"]:
        if (
            row["reason"] != "simulation_only"
            or row["proposal"]
            or not row["simulation"]
        ):
            continue
        current = row["current"]
        is_d = row["stage"].startswith("dterm")
        eligible = [
            (a, p)
            for a, p in peaks
            if p["frequency_hz"] < row["rate_hz"] / 2
            and (
                not is_d
                or positive(context[a].get("gains", {}).get("readings", {}), "d_power")
            )
        ]
        if not eligible:
            continue
        axis, peak = max(eligible, key=lambda item: item[1]["prominence_db"])
        sim = row["simulation"]
        step = min(round(current * 0.05), current - sim["lower"])
        if step > 0:
            stage = stages[row["stage"]]
            variant = replace(stage, cutoff=current - step)
            hz = np.array([peak["frequency_hz"]])
            attenuation = 20 * log10(
                abs(stage.transfer(hz)[0] / variant.transfer(hz)[0])
            )
            attach(
                row,
                AXES,
                -step,
                "filter_noise",
                axis=axis,
                frequency_hz=peak["frequency_hz"],
                attenuation_db=attenuation,
                delay_ms=sim["baseline_delay_ms"] * step / (current - step),
            )
