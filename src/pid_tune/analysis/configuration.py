"""Descriptive configuration differences. No identity or performance inference."""

import hashlib
import json
from dataclasses import dataclass
from math import isfinite

from pid_tune import i18n

from ..blackbox.firmware import ADVISOR_FAMILIES, BF4, TRYP, advisor_supported
from ..blackbox.headers import Session
from ..blackbox.settings import (
    BF4_SETTINGS,
    DICTIONARY_VERSION,
    LEGACY_RC,
    SESSION_READINGS,
    SETTINGS,
    TRYP_SETTINGS,
    parse_setting,
    resolve,
)

PROFILE = "configuration-v1"
FAMILIES = ADVISOR_FAMILIES | {"3.1.x"}
# Cross-generation comparisons concern nominal values only, never filter response.
SHARED = {
    "looptime",
    "pid_process_denom",
    "tpa_rate",
    "gyro_lpf1_static_hz",
    "dterm_lpf1_static_hz",
    "yaw_lowpass_hz",
    "gyro_notch_hz",
    "gyro_notch_cutoff",
    "dterm_notch_hz",
    "dterm_notch_cutoff",
}
VALID = {"present", "zero", "disabled"}


@dataclass(frozen=True)
class Value:
    value: str | int | float | dict | None = None
    state: str = "missing"
    source: str = ""
    raw: str = ""


@dataclass(frozen=True)
class Difference:
    group: str
    key: str
    unit: str
    a: Value
    b: Value
    status: str
    delta: int | float | None = None
    relative: float | None = None


def family(log):
    firmware = log.get("firmware")
    if log.get("family") == TRYP:
        return TRYP if advisor_supported(log) else "unknown"
    if firmware:
        actual = Session(0, 0, {"Firmware revision": firmware}, 0).family
        if log.get("family") and log["family"] != actual:
            return "unknown"
        return actual
    return log.get("family") or "unknown"


def read(log, key, spec):
    family_id = family(log)
    item = log["parameters"].get(key, {})
    source = item.get("source") or ""
    raw = item.get("raw")
    state = item.get("state", "missing")

    def invalid(reason):
        detail = str(raw) if raw is not None else ""
        if item.get("conflict"):
            detail += " · " + str(item["conflict"])
        if reason == "unit":
            detail += f" · {item.get('unit') or '?'}"
        return Value(None, reason, source, detail)

    if (
        family_id not in FAMILIES
        or (family_id == "3.1.x" and spec.legacy is None)
        or (key in LEGACY_RC and family_id != "3.1.x")
    ):
        return invalid("unsupported")
    if state not in VALID:
        return invalid(
            state
            if state in ("unsupported", "missing", "invalid", "ambiguous")
            else "invalid"
        )
    if item.get("unit") != spec.unit:
        return invalid("unit")
    if source != key and not (
        family_id == "3.1.x" and spec.legacy and source == spec.legacy
    ):
        return invalid("source")
    if item.get("conflict"):
        return invalid("ambiguous")
    if not isinstance(raw, str):
        return invalid("invalid")
    if family_id in BF4 | {TRYP} and (
        key
        in (
            "rollPID",
            "pitchPID",
            "yawPID",
            "d_max",
            "rc_smoothing_active_cutoffs_ff_sp_thr",
        )
        or (family_id == TRYP and key == "ff_weight")
    ):
        # Reconstruct the effective coefficients from native headers. A cached
        # normalized value alone cannot establish the base and ceiling of D.
        native = {
            k: v["raw"]
            for k, v in log["parameters"].items()
            if k != "d_max"
            and not (family_id == TRYP and k == "ff_weight")
            and isinstance(v.get("raw"), str)
        }
        expected = resolve(native, family_id)[key]
        if any(
            item.get(k) != expected.get(k)
            for k in ("raw", "normalized_raw", "derived_from")
        ):
            return invalid("invalid")
        parsed, value = expected["state"], expected["value"]
    else:
        parsed, value = parse_setting(key, spec, raw)
    if state != parsed or json.dumps(value, sort_keys=True) != json.dumps(
        item.get("value"), sort_keys=True
    ):
        return invalid("invalid")
    return Value(value, state, source, raw)


def component(v, label, spec):
    if not label or v.state not in VALID:
        return v
    value = v.value[label]
    return Value(
        value,
        "present" if value else "disabled" if spec.off_at_zero else "zero",
        v.source,
        v.raw,
    )


def difference(group, key, unit, a, b, *, blocked="", numeric=False, relative=False):
    reason = next(
        (
            reason
            for reason in (
                "ambiguous",
                "unit",
                "source",
                "invalid",
                "unsupported",
                "missing",
            )
            if reason in (a.state, b.state)
        ),
        blocked,
    )
    if reason:
        return Difference(group, key, unit, a, b, reason)
    status = "same" if (a.value, a.state) == (b.value, b.state) else "changed"
    delta = pct = None
    if numeric and "disabled" not in (a.state, b.state):
        delta = b.value - a.value
        if relative and a.value:
            pct = 100 * delta / a.value
    return Difference(group, key, unit, a, b, status, delta, pct)


def group(key):
    if key in SESSION_READINGS:
        return "session"
    if key.startswith(("rates", "rc", "rate_")):
        return "rates"
    if key.startswith("tpa"):
        return "tpa"
    if key == "d_min" or key.startswith("simplified_"):
        return "pid"
    if key.endswith("PID") or key.startswith(
        ("anti_gravity", "iterm", "ff_", "feedforward", "d_max", "use_integrated")
    ):
        return "pid"
    if key.startswith(("gyro", "dterm", "yaw_lowpass", "dyn_notch", "rpm_")):
        return "filters"
    if key.startswith(("motor", "dshot", "dyn_idle", "throttle_boost")):
        return "motors"
    return "logging"


def settings(a, b):
    fa, fb = family(a), family(b)
    specs = SETTINGS | LEGACY_RC if "3.1.x" in (fa, fb) else SETTINGS
    if TRYP in (fa, fb):
        specs = specs | TRYP_SETTINGS
    if fa in BF4 or fb in BF4:
        specs = specs | BF4_SETTINGS
    left = {k: read(a, k, s) for k, s in specs.items()}
    right = {k: read(b, k, s) for k, s in specs.items()}
    for key, spec in specs.items():
        blocked = ""
        if fa != fb and key not in SHARED:
            blocked = "family"
        elif (
            fa == fb
            and fa in ADVISOR_FAMILIES
            and key in ("rates", "rc_rates", "rc_expo")
        ):
            x, y = left["rates_type"], right["rates_type"]
            if x.state not in VALID or y.state not in VALID or x.value != y.value:
                blocked = "rates_type"
        for label in spec.labels or ("",):
            yield difference(
                group(key),
                f"{key}.{label}" if label else key,
                spec.unit,
                component(left[key], label, spec),
                component(right[key], label, spec),
                blocked=blocked,
                numeric=spec.unit not in ("enum", "bool"),
                relative=spec.unit in ("Hz", "s", "µs", "dHz", "deg/s")
                or key.endswith("PID")
                or key in ("ff_weight", "d_max"),
            )


def observation(value, source):
    if value is None or value == "":
        return Value()
    return Value(value, "present", source, str(value))


def meta(f, key, unit):
    v = f.log.get(key)
    if key == "modes":
        v = ", ".join(f.log.get("modes") or ())
    if (
        unit
        and v is not None
        and (type(v) not in (float, int) or not isfinite(v) or v <= 0)
    ):
        return Value(state="invalid")
    return observation(v, "session")


def compare(a, b):
    for key, unit in (
        ("firmware", ""),
        ("board", ""),
        ("modes", ""),
        ("nominal_hz", "Hz"),
        ("measured_hz", "Hz"),
    ):
        yield difference(
            "session",
            key,
            unit,
            meta(a, key, unit),
            meta(b, key, unit),
            numeric=bool(unit),
            relative=True,
        )
    for key, unit in (
        ("size_in", "in"),
        ("mass_g", "g"),
        ("motors", ""),
        ("kv_rpm_per_v", i18n.text("rpm/V")),
        ("poles", "poles"),
        ("props", ""),
        ("board", ""),
        ("esc", ""),
        ("battery", ""),
    ):
        x, y = (
            observation(
                getattr(f.snapshot, key, None),
                i18n.text("Profile confirmed"),
            )
            for f in (a, b)
        )
        yield difference(
            "hardware",
            "hardware." + key,
            unit,
            x,
            y,
            numeric=bool(unit),
            relative=unit in ("in", "g", i18n.text("rpm/V")),
        )
    yield difference(
        "hardware",
        "rpm.poles",
        "poles",
        observation(*a.poles),
        observation(*b.poles),
        numeric=True,
    )
    yield from settings(a.log, b.log)


def fingerprints(rows):
    comparable = [
        r
        for r in rows
        if r.group not in ("session", "hardware") and r.status in ("same", "changed")
    ]
    if not comparable:
        return None, None

    def digest(side):
        data = [
            (r.key, r.unit, getattr(r, side).value, getattr(r, side).state)
            for r in comparable
        ]
        return hashlib.sha256(
            json.dumps([PROFILE, DICTIONARY_VERSION, data]).encode()
        ).hexdigest()

    return digest("a"), digest("b")
