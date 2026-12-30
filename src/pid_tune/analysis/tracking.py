"""Duration-weighted setpoint tracking in continuous free-flight intervals."""

from collections.abc import Callable
from dataclasses import dataclass
from math import inf
from pathlib import Path

import numpy as np

from pid_tune import i18n

from ..blackbox.settings import AXES
from .contributions import Contributions, contributions
from .evidence import Evidence, FrequencyEvidence, evidence, frequency_evidence
from .explorer import Traces
from .maneuvers import Maneuver, detect
from .navigation import Selection
from .response import Response, reconstruct, welch


@dataclass(frozen=True)
class Filters:
    amplitude_min: float = 0
    amplitude_max: float = inf
    throttle: tuple[float, float] | None = None
    direction: str = "all"

    def __post_init__(self):
        if not 0 <= self.amplitude_min <= self.amplitude_max:
            raise ValueError(i18n.text("Check the amplitude limits."))
        if (
            self.throttle is not None
            and not 0 <= self.throttle[0] <= self.throttle[1] <= 100
        ):
            raise ValueError(i18n.text("Check the throttle limits."))
        if self.direction not in ("all", "positive", "negative", "zero"):
            raise ValueError(i18n.text("Unknown movement direction."))


@dataclass(frozen=True)
class Metrics:
    duration_us: int
    frames: int
    runs: int
    rms: float
    median_abs: float
    p95_abs: float
    mean: float
    peak_error: float
    peak_frame: int
    peak_us: int


@dataclass(frozen=True)
class PeakTrace:
    first: int
    time_ms: np.ndarray
    target: np.ndarray
    gyro: np.ndarray


def peak_trace(time, target, gyro, pairs, first, metrics) -> PeakTrace:
    """Copy only the continuous eligible interval around the signed peak."""
    peak = metrics.peak_frame - first
    left = int(time.searchsorted(metrics.peak_us - 100000))
    right = int(time.searchsorted(metrics.peak_us + 100000, side="right"))
    before = np.flatnonzero(~pairs[left:peak])
    after = np.flatnonzero(~pairs[peak : right - 1])
    if len(before):
        left += int(before[-1]) + 1
    if len(after):
        right = peak + int(after[0]) + 1
    sl = slice(left, right)
    return PeakTrace(
        first + left,
        (time[sl] - metrics.peak_us) / 1000,
        target[sl].copy(),
        gyro[sl].copy(),
    )


@dataclass(frozen=True)
class AxisResult:
    axis: str
    metrics: Metrics | None
    blockers: tuple[str, ...] = ()
    response: Response | None = None
    contributions: Contributions | None = None
    trace: PeakTrace | None = None
    evidence: tuple[Evidence, ...] = ()
    maneuvers: tuple[Maneuver, ...] = ()

    @property
    def frequency_facts(self) -> FrequencyEvidence | None:
        return frequency_evidence(self.axis, self.response) if self.response else None


@dataclass(frozen=True)
class Tracking:
    reference: str
    filters: Filters
    axes: tuple[AxisResult, ...]
    free_us: int
    start_us: int
    end_us: int
    method: str = "free-tracking-v1"


def measure_tracking(
    time: np.ndarray, error: np.ndarray, pairs: np.ndarray, first: int
) -> Metrics:
    # Each valid pair contributes half its duration to each endpoint. Keep
    # twice the weights in integer microseconds for exact quantile thresholds.
    dt = np.where(pairs, np.diff(time), 0)
    weights = np.zeros(len(time), dtype=np.int64)
    weights[:-1] += dt
    weights[1:] += dt
    frames = np.flatnonzero(weights)
    values = error[frames]
    weights = weights[frames]
    absolute = np.abs(values)
    peak = int(absolute.argmax())
    order = absolute.argsort()
    cumulative = weights[order].cumsum()
    total = int(cumulative[-1])

    def quantile(percent: int) -> float:
        rank = (total * percent + 99) // 100
        return float(absolute[order[cumulative.searchsorted(rank)]])

    return Metrics(
        duration_us=total // 2,
        frames=len(frames),
        runs=int(pairs[0]) + int(np.count_nonzero(pairs[1:] & ~pairs[:-1])),
        rms=float(np.sqrt(np.sum(values**2 * weights) / total)),
        median_abs=quantile(50),
        p95_abs=quantile(95),
        mean=float(np.sum(values * weights) / total),
        peak_error=float(values[peak]),
        peak_frame=first + int(frames[peak]),
        peak_us=int(time[frames[peak]]),
    )


def tracking(
    cache: Path,
    session: dict,
    reference: str,
    filters: Filters = Filters(),
    cancelled: Callable[[], bool] = lambda: False,
) -> Tracking:
    """Resolve the frozen explorer reference against the original native clock."""
    caps = session["capabilities"]
    signals = [
        f"{field}[{i}]"
        for i, axis in enumerate(AXES)
        if caps["axes"][axis]["tracking"]
        for field in ("setpoint", "gyroADC")
    ]
    if caps["mixer_throttle"]:
        signals.append("setpoint[3]")
    signals.extend(f"axis{k}[{i}]" for i in range(3) for k in "PIDF")
    signals.extend(f"rcCommand[{i}]" for i in range(3))
    signals.extend(["rssi", "motorMargin"])
    motors = [k for k in caps["conversions"] if k.startswith("motorHz[")]
    if session.get("parameters", {}).get("dshot_bidir", {}).get("value") == 0:
        motors = []
    signals.extend(motors)
    traces = Traces(cache / session["arrow"], session, signals)
    selected = Selection.decode(reference, traces)
    first, stop = traces.interval(selected.start, selected.end)
    time = traces.time[first:stop].astype(np.int64, copy=False)
    free = np.zeros(len(time) - 1, dtype=bool)
    if traces.by_time and caps["clock_valid"]:
        for left, right in session["free_flight_ranges"]:
            # Do not join touching segments, even if both are Acro.
            lo, hi = max(first, left), min(stop, right)
            if hi - lo > 1:
                free[lo - first : hi - first - 1] = True
        cuts = traces.cuts[(traces.cuts > first) & (traces.cuts < stop)]
        free[cuts - first - 1] = False
    free_us = int(np.sum(np.diff(time), where=free))

    def samples(name):
        return traces.values[name][first:stop].astype(np.float64, copy=False)

    eligible = np.ones(len(time), dtype=bool)
    margin = samples("motorMargin") if "motorMargin" in traces.values else None
    throttle = samples("setpoint[3]") if caps["mixer_throttle"] else None
    motor_values = [traces.values[k][first:stop] for k in motors]
    if filters.throttle is not None and throttle is not None:
        eligible = (throttle >= filters.throttle[0]) & (throttle <= filters.throttle[1])
    angular = {
        axis: (samples(f"setpoint[{i}]"), samples(f"gyroADC[{i}]"))
        for i, axis in enumerate(AXES)
        if caps["axes"][axis]["tracking"]
    }
    parameters = session.get("parameters", {})
    weights = parameters.get("ff_weight", {}).get("value") or {}
    rssi = samples("rssi") if "rssi" in traces.values else None
    results = []
    for i, axis in enumerate(AXES):
        if cancelled():
            raise InterruptedError
        blockers = list(caps["axes"][axis]["tracking_blockers"])
        if not traces.by_time and "invalid_clock" not in blockers:
            blockers.append("invalid_clock")
        if filters.throttle is not None and not caps["mixer_throttle"]:
            blockers.append("missing_throttle")
        if not blockers and not free_us:
            blockers.append("too_short" if len(time) < 2 else "no_free_interval")
        if blockers:
            results.append(AxisResult(axis, None, tuple(blockers)))
            continue
        target, gyro = angular[axis]
        error = target - gyro
        finite = np.isfinite(error)
        amp = np.abs(target)
        valid = (
            eligible
            & finite
            & (amp >= filters.amplitude_min)
            & (amp <= filters.amplitude_max)
        )
        if filters.direction == "positive":
            valid &= target > 0
        elif filters.direction == "negative":
            valid &= target < 0
        elif filters.direction == "zero":
            valid &= target == 0
        pairs = free & valid[:-1] & valid[1:]
        if not pairs.any():
            reason = (
                "filtered"
                if (free & finite[:-1] & finite[1:]).any()
                else "missing_samples"
            )
            results.append(AxisResult(axis, None, (reason,)))
            continue
        rate = session.get("measured_hz")
        response = (
            reconstruct(welch(time, target, gyro, pairs, rate, first, cancelled))
            if rate and 1 <= rate <= 100000
            else None
        )
        terms = {
            k: samples(f"axis{k}[{i}]")
            for k in "PIDF"
            if f"axis{k}[{i}]" in traces.values
        }
        detail = contributions(
            time,
            first,
            target,
            gyro,
            pairs,
            terms,
            {k: v for k, v in angular.items() if k != axis},
            rate,
            weights.get(axis),
            parameters.get("iterm_limit", {}).get("value"),
            margin=margin,
        )
        metrics = measure_tracking(time, error, pairs, first)
        rc = f"rcCommand[{i}]"
        observations = evidence(
            session,
            axis,
            i,
            time,
            first,
            pairs,
            error,
            metrics.rms,
            detail,
            samples(rc) if rc in traces.values else None,
            rssi,
            terms,
        )
        results.append(
            AxisResult(
                axis,
                metrics,
                trace=peak_trace(time, target, gyro, pairs, first, metrics),
                response=response,
                contributions=detail,
                evidence=observations,
                maneuvers=detect(
                    time,
                    target,
                    gyro,
                    pairs,
                    first,
                    response.spectrum,
                    {k: v[0] for k, v in angular.items() if k != axis},
                    throttle,
                    margin,
                    motor_values,
                    cancelled,
                )
                if response
                else (),
            )
        )
    return Tracking(
        reference, filters, tuple(results), free_us, selected.start, selected.end
    )
