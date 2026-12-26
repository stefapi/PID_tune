"""Descriptive F18 inputs scoped to one Tracking reference, filter set and axis."""

from dataclasses import dataclass

import numpy as np

from .contributions import Contributions, Span, _runs
from .response import RELATIVE_FLOOR, Response


@dataclass(frozen=True)
class Measurement:
    key: str
    value: float | None
    unit: str
    count: int
    eligible: int
    basis: str
    # Native [first, stop) intervals in the parent session.
    ranges: np.ndarray
    fields: tuple[str, ...]
    nearest: int | None = None


@dataclass(frozen=True)
class Parameter:
    key: str
    value: int | None
    state: str
    source: str | None
    unit: str


@dataclass(frozen=True)
class Evidence:
    target: str
    primary: Measurement
    counterpart: Measurement
    context: tuple[Measurement, ...]
    parameters: tuple[Parameter, ...]
    limits: tuple[str, ...]
    method: str = "acro-evidence-v1"

    @property
    def paired(self) -> bool:
        return self.primary.value is not None and self.counterpart.value is not None


def _ranges(spans: tuple[Span, ...]) -> np.ndarray:
    return np.array([(s.first, s.stop) for s in spans], dtype=np.int64).reshape(-1, 2)


def _intervals(mask, first):
    return _runs(mask) + np.array([first, first + 1])


def _radio(time, first, pairs, error, command, rssi, fields, rc, tracking):
    """Intervals between observed changes, never between receiver packets."""
    limits = ["rc_not_packets"]
    if command is None:
        limits.append("missing_rc")
        valid = np.zeros_like(pairs)
        changes = np.empty(0, dtype=int)
    else:
        valid = pairs & np.isfinite(command[:-1]) & np.isfinite(command[1:])
        changes = np.flatnonzero(valid & (command[:-1] != command[1:])) + 1
        if not valid.any():
            limits.append("invalid_rc")
        elif not changes.size:
            limits.append("constant_rc")
    # Two successive changes must belong to the same continuous valid run.
    breaks = np.cumsum(~valid)
    same = np.diff(breaks[changes - 1]) == 0
    intervals = np.diff(time[changes])[same] / 1000
    starts = changes[:-1][same] - 1
    ends = changes[1:][same] + 1
    ranges = np.column_stack((starts, ends)) + first
    if not intervals.size:
        limits.append("few_changes")
    if not same.all():
        limits.append("rc_cuts")
    median, p95 = (
        map(float, np.percentile(intervals, [50, 95]))
        if intervals.size
        else (None, None)
    )

    def spacing(key, value):
        return Measurement(
            key,
            value,
            "ms",
            len(intervals),
            max(0, len(changes) - 1),
            "intervals",
            ranges,
            (rc,),
            int(np.argmin(abs(intervals - value))) if value is not None else None,
        )

    dt = np.diff(time)[valid]
    rms = None
    if len(dt):
        e2 = error**2
        rms = float(
            np.sqrt(np.sum((e2[:-1][valid] + e2[1:][valid]) * dt) / (2 * dt.sum()))
        )
    counter = Measurement(
        "error_rms",
        rms,
        "deg/s",
        len(dt),
        int(pairs.sum()),
        "pairs",
        _intervals(valid, first),
        (*tracking, rc),
    )
    extras = [spacing("rc_median", median)]
    for name in ("rxSignalReceived", "rxFlightChannelsValid"):
        if name not in fields:
            limits.append("missing_" + name)
    if rssi is not None:
        ok = valid & np.isfinite(rssi[:-1]) & np.isfinite(rssi[1:])
        if ok.any():
            low = float(min(rssi[:-1][ok].min(), rssi[1:][ok].min()))
            extras.append(
                Measurement(
                    "rssi_min",
                    low,
                    "raw",
                    int(ok.sum()),
                    len(dt),
                    "pairs",
                    _intervals(ok, first),
                    ("rssi",),
                )
            )
        else:
            limits.append("invalid_rssi")
    else:
        limits.append("missing_rssi")
    return spacing("rc_p95", p95), counter, tuple(extras), limits


def evidence(
    session: dict,
    axis: str,
    index: int,
    time: np.ndarray,
    first: int,
    pairs: np.ndarray,
    error: np.ndarray,
    rms: float,
    detail: Contributions,
    command: np.ndarray | None,
    rssi: np.ndarray | None,
    terms: dict[str, np.ndarray],
) -> tuple[Evidence, ...]:
    settings = session.get("parameters", {})

    def parameter(key, component=None):
        data = settings.get(key, {})
        value = data.get("value")
        if component:
            value = value.get(component) if isinstance(value, dict) else None
        state = data.get("state", "missing")
        if value == 0 and state == "present":
            state = "zero"
        return Parameter(
            key + ("." + component if component else ""),
            value,
            state,
            data.get("source"),
            data.get("unit", "raw"),
        )

    tracking = (f"setpoint[{index}]", f"gyroADC[{index}]")
    count = int(pairs.sum())
    duration = int(np.diff(time)[pairs].sum())
    follow = Measurement(
        "error_rms",
        rms,
        "deg/s",
        count,
        count,
        "pairs",
        _intervals(pairs, first),
        tracking,
    )

    def event(kind, key, attribute, unit, term=None):
        cases = [g for g in detail.gestures if g.kind == kind]
        usable = [g for g in cases if getattr(g, attribute) is not None]
        values = np.array([abs(getattr(g, attribute)) for g in usable])
        value = float(np.median(values)) if usable else None
        fields = tracking + ((f"axis{term}[{index}]",) if term else ())
        return Measurement(
            key,
            value,
            unit,
            len(usable),
            len(cases),
            kind,
            _ranges(tuple(g.span for g in usable)),
            fields,
            int(np.argmin(abs(values - value))) if value is not None else None,
        )

    rebound = event("stop", "rebound", "rebound", "deg/s")
    power = Measurement(
        "d_power",
        detail.band_power,
        "raw²",
        detail.windows,
        detail.candidate_windows,
        "windows",
        _ranges(detail.band_spans),
        (f"axisD[{index}]",),
    )
    measures = {
        "P": (follow, rebound),
        "I": (
            event("drift", "i_delta", "i_delta", "raw", "I"),
            event("drift", "i_return", "i_residual", "raw", "I"),
        ),
        "D": (event("stop", "d_peak", "d_peak", "raw", "D"), power),
        "F": (
            event("attack", "f_peak", "f_peak", "raw", "F"),
            event("attack", "attack_error", "error_mean", "deg/s"),
        ),
    }
    result = []
    for term in detail.terms:
        k = term.name
        primary, counter = measures[k]
        param = parameter("ff_weight", axis) if k == "F" else parameter(axis + "PID", k)
        parameters: tuple[Parameter, ...] = (param,)
        limits = []
        if term.state != "active":
            limits.append("term_" + term.state)
        if term.duration_us and term.duration_us < duration:
            limits.append("partial_term")
        if k == "F":
            parameters += tuple(
                parameter(name)
                for name in (
                    "feedforward_boost",
                    "feedforward_smooth_factor",
                    "feedforward_jitter_factor",
                )
            )
            if detail.ff_weight == 0:
                limits.append("ff_disabled")
        if k == "I":
            parameters += (parameter("iterm_limit"),)
            if detail.i_limit is None:
                limits.append("unknown_i_limit")
        if k == "D":
            parameters += (parameter("d_max", axis),)
            limits.append("filter_delay")
        valid = np.zeros_like(pairs)
        if k in terms:
            finite = np.isfinite(terms[k])
            valid = pairs & finite[:-1] & finite[1:]
        activity = Measurement(
            "term_rms",
            term.rms,
            "raw",
            int(valid.sum()),
            count,
            "pairs",
            _intervals(valid, first),
            (f"axis{k}[{index}]",),
        )
        context = (activity, rebound) if k == "D" else (activity,)
        if param.value is None:
            limits.append("missing_parameter")
        if primary.value is None:
            limits.append("no_primary")
        if counter.value is None:
            limits.append("no_counterpart")
        if any(m.count < m.eligible for m in (primary, counter)):
            limits.append("partial_cases")
        result.append(Evidence(k, primary, counter, context, parameters, tuple(limits)))
    rc = f"rcCommand[{index}]"
    primary, counter, extras, limits = _radio(
        time, first, pairs, error, command, rssi, session["fields"], rc, tracking
    )
    if primary.value is None:
        limits.append("no_primary")
    if counter.value is None:
        limits.append("no_counterpart")
    params = tuple(
        parameter(key, axis) for key in ("rc_rates", "rc_expo", "rates", "rate_limits")
    )
    result.append(Evidence("radio", primary, counter, extras, params, tuple(limits)))
    return tuple(result)


@dataclass(frozen=True)
class FrequencyEvidence:
    """Observation only. A coverage boundary is never a suggested filter cutoff."""

    axis: str
    windows: int
    clock_rejections: int
    resolution_hz: float
    input_floor: float
    bands: tuple[tuple[float, float], ...]
    exclusions: tuple[tuple[float, float, str], ...]
    wiener_refusal: str
    method: str = "acro-welch-facts-v1"


def frequency_evidence(axis: str, response: Response) -> FrequencyEvidence:
    s = response.spectrum
    bands = []
    exclusions = []
    for region in s.regions:
        first = max(1, region.start)
        if first >= region.stop:
            continue
        lo, hi = float(s.frequency[first]), float(s.frequency[region.stop - 1])
        if region.reason:
            exclusions.append((lo, hi, region.reason))
        else:
            bands.append((lo, hi))
    return FrequencyEvidence(
        axis,
        len(s.starts),
        s.rejected_clock,
        float(s.frequency[1]),
        max(1e-12, float(s.input_psd.max()) * RELATIVE_FLOOR),
        tuple(bands),
        tuple(exclusions),
        response.refusal,
    )
