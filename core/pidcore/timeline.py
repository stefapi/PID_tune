"""Summarize the original clock without interpolating across missing frames."""

import numpy as np
import pyarrow as pa

from .headers import Session, nominal_hz


def intervals(mask: np.ndarray) -> list[list[int]]:
    """Half-open frame ranges, independent of IO batch size."""
    edges = np.flatnonzero(np.diff(mask.astype(np.int8), prepend=0, append=0))
    return edges.reshape(-1, 2).tolist()


def timeline(data: pa.Table, session: Session) -> dict:
    times = data.column("time").to_numpy()
    delta = np.diff(times)
    positive = delta[delta > 0]
    period = float(np.median(positive)) if positive.size else None
    gap = delta > 1.5 * period if period else np.zeros(len(delta), dtype=bool)
    backwards = delta < 0
    repeats = delta == 0
    cuts = np.flatnonzero(gap | backwards | repeats) + 1
    edges = np.r_[0, cuts, len(times)]
    valid = positive[positive <= 1.5 * period] if period else positive
    measured = round(1e6 / valid.mean(), 2) if valid.size else None
    nominal = nominal_hz(session.headers)
    warnings = []
    if backwards.any() or repeats.any() or period is None:
        warnings.append("invalid_clock")
    if measured and nominal and abs(measured / nominal - 1) > 0.1:
        warnings.append("unexpected_sample_rate")
    if gap.any():
        warnings.append("gaps")
    if session.family == "unknown":
        warnings.append("unknown_firmware")
    if "setpoint[0]" not in data.column_names:
        warnings.append("missing_setpoint")
    if session.headers.get("blackbox_high_resolution", "0") not in {"0", "1"}:
        warnings.append("unknown_scale")
    flags = None
    armed = None
    sweeps = None
    if "flightModeFlags" in data.column_names and session.family != "unknown":
        flag_column = data.column("flightModeFlags")
        if flag_column.null_count:
            warnings.append("incomplete_arming")
        flags = flag_column.fill_null(0).to_numpy()
        armed = intervals((flags & 1) != 0)
    else:
        warnings.append("unknown_arming")
    # Only the 2025.12 corpus convention is covered. DEBUG_CHIRP alone
    # does not mean an excitation is actually present.
    if (
        flags is not None
        and session.family == "2025.12.x"
        and session.headers.get("debug_mode") == "97"
        and "debug[0]" in data.column_names
    ):
        phase = data.column("debug[0]").to_numpy()
        candidates = intervals((flags & 64) != 0)
        sweeps = []
        for start, end in candidates:
            if np.ptp(phase[start:end]) < 30000 or end - start < 2:
                warnings.append("unconfirmed_chirp")
                continue
            axis = None
            if all(f"setpoint[{i}]" in data.column_names for i in range(3)):
                std = [
                    data.column(f"setpoint[{i}]")
                    .slice(start, end - start)
                    .to_numpy()
                    .std()
                    for i in range(3)
                ]
                if max(std) > 2 * sorted(std)[1]:
                    axis = ("roll", "pitch", "yaw")[int(np.argmax(std))]
            sweeps.append(
                {
                    "start": start,
                    "end": end,
                    "axis": axis,
                    "start_us": int(times[start]),
                    "last_us": int(times[end - 1]),
                }
            )
    return {
        "frames": len(times),
        "first_us": int(times[0]),
        "last_us": int(times[-1]),
        "duration_s": None if backwards.any() else float((times[-1] - times[0]) / 1e6),
        "nominal_hz": nominal,
        "measured_hz": measured,
        "gaps": int(gap.sum()),
        "counter_returns": int(backwards.sum()),
        "duplicate_times": int(repeats.sum()),
        "continuous_ranges": np.column_stack([edges[:-1], edges[1:]]).tolist(),
        "armed_ranges": armed,
        "chirp": sweeps,
        "warnings": sorted(set(warnings)),
    }
