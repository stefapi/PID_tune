"""Signal prerequisites and optional linear conversions, independent of tuning."""

import re

import pyarrow as pa
import pyarrow.compute as pc

from pid_tune import i18n

from ..blackbox.firmware import ADVISOR_FAMILIES, TRYP
from ..blackbox.settings import AXES

ERPM_SCALE = {"2025.12.x": 100, "4.5.x": 100}


def erpm_scale(family, settings):
    """Electrical RPM per logged tick, before accounting for motor poles."""
    if family == TRYP:
        if (
            settings.get("tryp_electrical_schema", {}).get("value") == 3
            and settings.get("dshot_bidir", {}).get("value") == 1
        ):
            return 100
        return None
    return ERPM_SCALE.get(family)


def pole_pairs(poles: int) -> int:
    if type(poles) is not int or not 2 <= poles <= 254 or poles % 2:
        raise ValueError(i18n.text("Number of pairs required between 2 and 254"))
    return poles // 2


def convert(batch: pa.RecordBatch, conversion: dict) -> pa.Array:
    """Apply a reported conversion on demand without replacing native columns."""
    values = batch.column(conversion["source"]).cast(pa.float64())
    relative = pc.call_function(
        "subtract", [values, pa.scalar(float(conversion["origin"]))]
    )
    return pc.call_function(
        "multiply", [relative, pa.scalar(float(conversion["factor"]))]
    )


def capabilities(result: dict, settings: dict, family: str) -> dict:
    fields = result["fields"]
    clock = not {"invalid_clock", "unexpected_sample_rate"}.intersection(
        result["warnings"]
    )
    free = bool(result["free_flight_ranges"])

    def angular(name: str) -> bool:
        return fields.get(name, {}).get("unit") == "deg/s"

    axes = {}
    for i, axis in enumerate(AXES):
        gyro = f"gyroADC[{i}]"
        target = f"setpoint[{i}]"
        pre = f"gyroUnfilt[{i}]"

        blockers = []
        if not clock:
            blockers.append("invalid_clock")
        for name in (target, gyro):
            if name not in fields:
                blockers.append(f"missing:{name}")
            elif not angular(name):
                blockers.append(f"unknown_scale:{name}")
        axes[axis] = {
            "gyro": angular(gyro),
            "setpoint": angular(target),
            "gyro_pair": clock and angular(gyro) and angular(pre),
            "contributions": [k for k in "PIDF" if f"axis{k}[{i}]" in fields],
            "tracking": not blockers,
            "tracking_blockers": blockers,
            "free_flight_tracking": free and not blockers,
        }
    derived = {}
    unavailable = {}
    limits = settings["motorOutput"]["value"]
    poles = settings["motor_poles"]["value"]
    for name in fields:
        match = re.fullmatch(r"(motor|eRPM)\[([0-9]+)\]", name)
        if not match:
            continue
        if match[1] == "motor":
            output = f"motorPercent[{match[2]}]"
            if limits is None:
                unavailable[output] = "motorOutput:" + settings["motorOutput"]["state"]
                continue
            origin = limits["min"]
            factor = 100 / (limits["max"] - origin)
            unit = "%"
        else:
            output = f"motorHz[{match[2]}]"
            scale = erpm_scale(family, settings)
            if not scale or fields[name].get("unit") != "raw_eRPM":
                unavailable[output] = "unknown_erpm_scale"
                continue
            if poles is None:
                unavailable[output] = "motor_poles:" + settings["motor_poles"]["state"]
                continue
            origin = 0
            factor = scale / (60 * pole_pairs(poles))
            unit = "Hz"
        derived[output] = {
            "source": name,
            "origin": origin,
            "factor": factor,
            "unit": unit,
        }
    return {
        "inspect": True,
        "compatibility": {
            "decoded": True,
            "angular_units": all(a["gyro"] and a["setpoint"] for a in axes.values()),
            "mode_identified": any(
                segment["armed"] is not None
                and segment["mode"] not in ("ambiguous", "unknown")
                for segment in result.get("flight_segments", [])
            ),
            "advisor_eligible": family in ADVISOR_FAMILIES
            and any(a["free_flight_tracking"] for a in axes.values()),
        },
        "clock_valid": clock,
        "free_flight": free,
        "chirp_detection": result["chirp"] is not None,
        "setpoint_xyz": all(a["setpoint"] for a in axes.values()),
        "axes": axes,
        "mixer_throttle": fields.get("setpoint[3]", {}).get("unit") == "%",
        "rc_throttle_raw": "rcCommand[3]" in fields,
        "debug": [name for name in fields if name.startswith("debug[")],
        "conversions": derived,
        "unavailable_conversions": unavailable,
        "tuning": False,
    }
