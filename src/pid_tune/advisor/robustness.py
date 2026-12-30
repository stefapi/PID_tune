"""One session-local peak omission test. Never substitute its suggestions."""

from math import sqrt

import numpy as np

from ..analysis.sensitivity import RADIUS_US
from ..analysis.timeline import intervals
from ..blackbox.settings import AXES
from .observations import link


def candidate(time, signal, ranges):
    """Energy near the absolute peak, clipped to one finite continuous run."""
    peak = 0.0
    count = 0
    energy = 0.0
    for a, b in ranges:
        values = signal[a:b]
        valid = np.isfinite(values)
        if not valid.any():
            continue
        count += int(valid.sum())
        energy += float(np.sum(values[valid] ** 2))
        magnitude = np.where(valid, np.abs(values), -1)
        j = int(magnitude.argmax())
        if magnitude[j] > peak:
            peak = float(magnitude[j])
            anchor = a + j
            start, end = a, b
    if not energy:
        return None
    t = int(time[anchor])
    first = max(start, int(time.searchsorted(t - RADIUS_US)))
    stop = min(end, int(time.searchsorted(t + RADIUS_US, side="right")))
    for left, right in intervals(np.isfinite(signal[first:stop])):
        if first + left <= anchor < first + right:
            first, stop = first + left, first + right
            break
    removed = float(np.sum(signal[first:stop] ** 2))
    remaining = count - (stop - first)
    return {
        "first": first,
        "stop": stop,
        "anchor": anchor,
        "time_s": (t - int(time[0])) / 1e6,
        "frames": count,
        "remaining": remaining,
        "rms": sqrt(energy / count),
        "outside_rms": sqrt(max(0.0, energy - removed) / remaining)
        if remaining
        else None,
        "energy_pct": min(100.0, 100 * removed / energy),
    }


def strongest(data, cancelled):
    if not data.by_time:
        return None
    ranges = data.session["free_flight_ranges"]
    best = None
    for i, axis in enumerate(AXES):
        if cancelled():
            raise InterruptedError
        x, y, d = f"setpoint[{i}]", f"gyroADC[{i}]", f"axisD[{i}]"
        if not all(
            k in data.channels and data.channels[k].unit == "deg/s" for k in (x, y)
        ):
            continue
        for kind in ("error", "D"):
            if kind == "D" and (
                d not in data.channels or data.channels[d].unit != "raw"
            ):
                continue
            signal = (
                data.values[d].astype(float)
                if kind == "D"
                else data.values[x].astype(float) - data.values[y]
            )
            peak = candidate(data.time, signal, ranges)
            if peak and (not best or peak["energy_pct"] > best["energy_pct"]):
                best = peak | {"axis": axis, "signal": kind}
                best["reference"] = link(
                    data,
                    axis,
                    peak["first"],
                    peak["stop"],
                    peak["anchor"],
                    [x, y, f"error[{i}]", d, "setpoint[3]", "motorMargin"],
                )
    return best


def omit(ranges, first, stop):
    out = []
    for a, b in ranges:
        if a < first:
            out.append([a, min(first, b)])
        if b > stop:
            out.append([max(stop, a), b])
    return out


def targets(plan):
    """Keep only signatures. The replay's actual values must never become trials."""
    result = {}
    for row in (*plan["gains"]["rows"], *plan["filters"]["stages"], plan["advanced"]):
        if h := row.get("hypothesis"):
            result[h["parameter"]] = tuple(
                h.get(k) for k in ("reason", "value", "lower", "upper", "axes", "unit")
            ) + (h["evidence"].get("axis"),)
    for key, p in plan["synthesis"]["proposals"].items():
        result[key] = ("qualified", p["first_trial"], p["lower"], p["upper"], None)
    return result


def evaluate(session, plan, peak, replay):
    original = targets(plan)
    report = {
        "profile": "acro-peak-replay-v1",
        "peak": peak,
        "status": "unavailable",
        "targets": dict.fromkeys(original, "untested"),
        "checks": {},
    }
    hz = session.get("measured_hz")
    if not peak or not hz:
        return report
    if peak["remaining"] < hz or 10 * peak["remaining"] < 9 * peak["frames"]:
        report["status"] = "short"
        return report
    if not original and peak["energy_pct"] < 50:
        report["status"] = "not_needed"
        return report
    ranges = omit(session["free_flight_ranges"], peak["first"], peak["stop"])
    alternate = replay(
        dict(
            session,
            free_flight_ranges=ranges,
            free_flight_frames=sum(b - a for a, b in ranges),
        )
    )
    after = targets(alternate)
    report["status"] = "replayed"
    for key, value in original.items():
        report["targets"][key] = (
            "absent"
            if key not in after
            else "unchanged"
            if value == after[key]
            else "axis_changed"
            if value[:-1] == after[key][:-1]
            else "changed"
        )
    for key, check in plan["checks"].items():
        other = alternate["checks"][key]
        if (
            check["status"] != other["status"]
            or check["blocked_by"] != other["blocked_by"]
        ):
            report["checks"][key] = {
                "status": other["status"],
                "blocked_by": other["blocked_by"],
            }
    return report
