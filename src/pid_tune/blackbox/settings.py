"""Versioned settings found in the qualified Blackbox header families."""

import re
from dataclasses import dataclass

from .firmware import BF4, TRYP

DICTIONARY_VERSION = 6
# Live receiver estimates, not settings entered by the pilot.
SESSION_READINGS = frozenset(
    {"rc_smoothing_active_cutoffs_ff_sp_thr", "rc_smoothing_rx_smoothed"}
)
AXES = ("roll", "pitch", "yaw")


@dataclass(frozen=True)
class Setting:
    unit: str = "raw"
    labels: tuple[str, ...] = ()
    off_at_zero: bool = False
    legacy: str | None = None  # None: unsupported, empty: same spelling


# Labels are part of the schema. Never infer an axis from a short vector.
SETTINGS = {
    "chirp_frequency_start_deci_hz": Setting("dHz"),
    "chirp_frequency_end_deci_hz": Setting("dHz"),
    "chirp_time_seconds": Setting("s"),
    "looptime": Setting("µs", legacy=""),
    "pid_process_denom": Setting("count", legacy=""),
    "rpm_filter_weights": Setting("%", ("1", "2", "3")),
    "rpm_filter_fade_range_hz": Setting("Hz"),
    "gyro_lpf1_dyn_expo": Setting(),
    "dterm_lpf1_dyn_expo": Setting(),
    **{f"{axis}PID": Setting("raw", ("P", "I", "D"), legacy="") for axis in AXES},
    "ff_weight": Setting("raw", AXES),
    "d_max": Setting("raw", AXES),
    "rates": Setting("raw", AXES, legacy=""),
    "rates_type": Setting("enum"),
    "rc_rates": Setting("raw", AXES),
    "rc_expo": Setting("%", AXES),
    "rate_limits": Setting("deg/s", AXES),
    "debug_mode": Setting("enum", off_at_zero=True, legacy=""),
    "motorOutput": Setting("raw", ("min", "max"), legacy=""),
    "motor_output_limit": Setting("%"),
    "motor_poles": Setting("poles"),
    "dshot_bidir": Setting("bool", off_at_zero=True),
    "tpa_rate": Setting("%", legacy="dynThrPID"),
    "tpa_breakpoint": Setting("raw", legacy=""),
    "tpa_mode": Setting("enum"),
    "tpa_low_rate": Setting("%"),
    "tpa_low_breakpoint": Setting(),
    "tpa_low_always": Setting("bool"),
    "throttle_boost": Setting(),
    "iterm_relax_type": Setting("enum"),
    "anti_gravity_gain": Setting(off_at_zero=True),
    "anti_gravity_cutoff_hz": Setting("Hz"),
    "anti_gravity_p_gain": Setting(),
    "dyn_idle_min_rpm": Setting("100 rpm", off_at_zero=True),
    "dyn_idle_p_gain": Setting(),
    "dyn_idle_i_gain": Setting(),
    "dyn_idle_d_gain": Setting(),
    "dyn_idle_max_increase": Setting(),
    "rc_smoothing": Setting("bool", off_at_zero=True),
    "rc_smoothing_auto_factor": Setting(),
    "rc_smoothing_auto_factor_throttle": Setting(),
    "rc_smoothing_setpoint_cutoff": Setting("Hz"),
    "rc_smoothing_throttle_cutoff": Setting("Hz"),
    "rc_smoothing_active_cutoffs_ff_sp_thr": Setting("Hz", ("setpoint", "throttle")),
    "rc_smoothing_rx_smoothed": Setting("Hz"),
    "iterm_limit": Setting("raw"),
    "iterm_relax": Setting("enum", off_at_zero=True),
    "iterm_relax_cutoff": Setting("Hz"),
    "use_integrated_yaw": Setting("bool", off_at_zero=True),
    "blackbox_high_resolution": Setting("bool", off_at_zero=True),
    "gyro_lpf1_static_hz": Setting("Hz", legacy="gyro_lowpass_hz"),
    "dterm_lpf1_static_hz": Setting("Hz", legacy="dterm_lpf_hz"),
    "gyro_lpf1_type": Setting("enum", legacy="gyro_soft_type"),
    "dterm_lpf1_type": Setting("enum", legacy="dterm_filter_type"),
    "yaw_lowpass_hz": Setting("Hz", off_at_zero=True, legacy="yaw_lpf_hz"),
    "gyro_notch_hz": Setting("Hz", ("1", "2"), True, ""),
    "gyro_notch_cutoff": Setting("Hz", ("1", "2"), legacy=""),
    "dterm_notch_hz": Setting("Hz", off_at_zero=True, legacy=""),
    "dterm_notch_cutoff": Setting("Hz", legacy=""),
    "dyn_notch_count": Setting("count", off_at_zero=True),
    "dyn_notch_min_hz": Setting("Hz"),
    "dyn_notch_max_hz": Setting("Hz"),
    "dyn_notch_q": Setting(),
    "rpm_filter_harmonics": Setting("count", off_at_zero=True),
    "rpm_filter_min_hz": Setting("Hz"),
    "rpm_filter_lpf_hz": Setting("Hz"),
    "rpm_filter_q": Setting(),
    "feedforward_boost": Setting(),
    "feedforward_smooth_factor": Setting(),
    "feedforward_jitter_factor": Setting(),
}
for prefix in ("gyro", "dterm"):
    SETTINGS[f"{prefix}_lpf1_dyn_hz"] = Setting("Hz", ("min", "max"))
    SETTINGS[f"{prefix}_lpf2_type"] = Setting("enum")
    SETTINGS[f"{prefix}_lpf2_static_hz"] = Setting("Hz", off_at_zero=True)


LEGACY_RC = {
    key: Setting(unit, legacy="")
    for key, unit in (
        ("rcRate", "raw"),
        ("rcYawRate", "raw"),
        ("rcExpo", "%"),
        ("rcYawExpo", "%"),
    )
}


def parse_setting(key: str, spec: Setting, raw: str) -> tuple[str, int | dict | None]:
    parts = raw.split(",")
    if len(parts) != (len(spec.labels) or 1) or any(
        not re.fullmatch(r"-?[0-9]{1,10}", p.strip()) for p in parts
    ):
        return "invalid", None
    values = [int(p) for p in parts]
    if (
        (spec.unit == "bool" and values[0] not in (0, 1))
        or (spec.unit in {"Hz", "count", "enum", "deg/s"} and min(values) < 0)
        or (key == "dyn_idle_min_rpm" and values[0] < 0)
        or (key == "iterm_limit" and values[0] <= 0)
        or (key == "motor_poles" and not (2 <= values[0] <= 254 and values[0] % 2 == 0))
        or (key == "motorOutput" and not 0 <= values[0] < values[1])
        or (key.endswith("_dyn_hz") and values[0] > values[1])
    ):
        return "invalid", None
    state = "present"
    if not any(values):
        state = "disabled" if spec.off_at_zero else "zero"
    return state, dict(
        zip(spec.labels, values, strict=True)
    ) if spec.labels else values[0]


# Retain the native controls in addition to the effective PID values. Do not
# change existing configuration signatures for 3.1 or 2025.12 profiles.
BF4_SETTINGS = {
    "d_min": Setting("raw", AXES),
    **{
        f"simplified_{key}": Setting("%")
        for key in (
            "master_multiplier",
            "i_gain",
            "d_gain",
            "pi_gain",
            "dmax_gain",
            "feedforward_gain",
            "pitch_d_gain",
            "pitch_pi_gain",
        )
    },
}


def normalize_bf4(result):
    # The 4.x FF / setpoint / throttle triple became a pair in 2025.12.
    key = "rc_smoothing_active_cutoffs_ff_sp_thr"
    smooth = result[key]
    if smooth["raw"] is not None:
        raw = smooth["raw"]
        parts = raw.split(",")
        if len(parts) == 3 and parts[0].strip().isdigit():
            smooth["normalized_raw"] = ",".join(parts[1:])
            smooth["state"], smooth["value"] = parse_setting(
                key, SETTINGS[key], smooth["normalized_raw"]
            )
        else:
            smooth.update(state="invalid", value=None)

    # In 4.3/4.5 PID.D is the upper coefficient when 0 < d_min < PID.D.
    # Expose the same base/ceiling semantics as 2025.12, retaining native data.
    floor = result["d_min"]
    ceiling = result["d_max"]
    maxima = []
    for axis in AXES:
        key = axis + "PID"
        item = result[key]
        if item["value"] is None:
            continue
        d = item["value"]["D"]
        low = floor["value"][axis] if floor["value"] else None
        if (
            low is None
            or not 0 <= low <= 255
            or not 0 <= d <= 255
            or ceiling["raw"] is not None
        ):
            item.update(state="ambiguous", value=None)
            continue
        active = 0 < low < d
        maxima.append(d if active else 0)
        if active:
            item["normalized_raw"] = item["raw"].rsplit(",", 1)[0] + "," + str(low)
            item["value"]["D"] = low
    if len(maxima) == len(AXES):
        raw = ",".join(map(str, maxima))
        state, value = parse_setting("d_max", SETTINGS["d_max"], raw)
        ceiling.update(
            raw=raw,
            state=state,
            value=value,
            source="d_max",
            derived_from=["rollPID", "pitchPID", "yawPID", "d_min"],
        )
    elif ceiling["raw"] is not None:
        ceiling.update(state="ambiguous", value=None)


def resolve(headers: dict[str, str], family: str) -> dict:
    result: dict[str, dict] = {}
    definitions = SETTINGS | BF4_SETTINGS if family in BF4 else SETTINGS
    if family == "unknown":
        # Preserve historical spellings as raw evidence, without decoding them.
        definitions = SETTINGS | {
            spec.legacy: spec
            for key, spec in SETTINGS.items()
            if key.startswith(("gyro_", "dterm_"))
            and spec.legacy in headers
            and spec.legacy
        }
    if family == "3.1.x":
        # Separate scalar roll/pitch and yaw settings, not modern triplets.
        definitions = SETTINGS | LEGACY_RC
    for key, spec in definitions.items():
        source = key
        raw = headers.get(key)
        value = None
        if (
            family == "unknown"
            or (family == "3.1.x" and spec.legacy is None)
            or (
                family == TRYP
                and key
                not in {"looptime", "pid_process_denom", "motorOutput", "motor_poles"}
            )
        ):
            state = "unsupported"
        else:
            alias = spec.legacy if family == "3.1.x" else None
            if alias and alias in headers:
                if raw is not None and headers[alias] != raw:
                    result[key] = {
                        "source": key,
                        "unit": spec.unit,
                        "raw": raw,
                        "state": "ambiguous",
                        "value": None,
                        "conflict": {alias: headers[alias]},
                    }
                    continue
                source = alias
                raw = headers[source]
            state, value = (
                ("missing", None) if raw is None else parse_setting(key, spec, raw)
            )
        result[key] = {
            "raw": raw,
            "unit": spec.unit,
            "state": state,
            "source": source if raw is not None else None,
            "value": value,
        }
    if family in BF4:
        normalize_bf4(result)
    return result
