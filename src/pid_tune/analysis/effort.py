"""Descriptive timing and effort per session, axis and flight mode."""

from dataclasses import dataclass
from math import sqrt

import numpy as np

from .events import detect
from .stop_response import measure
from .timeline import intervals


@dataclass(frozen=True)
class Timing:
    frames: int
    raw: float
    lag_ms: float | None = None
    residual: float | None = None
    reduction_pct: float | None = None
    at_limit: bool = False
    aligned_pct: float | None = None
    weak: bool = False


@dataclass(frozen=True)
class Band:
    count: int
    median: float
    p95: float


@dataclass(frozen=True)
class Effort:
    frames: int
    rms: float
    relative_pct: float | None
    timing: Timing | None
    d_rms: float | None
    d_band: Band | None
    gyro_band: Band | None
    stops: int
    complete: int
    rebounds: int
    motor_pct: tuple[float, float] | None


def alignment(x, y, ranges, hz, cancelled=lambda: False):
    """Minimize SSE for causal lags on a fixed support, never across cuts."""
    limit = round(0.150 * hz)
    runs = [(a, b - limit) for a, b in ranges if b - a > limit]
    count = sum(b - a for a, b in runs)
    if not count or limit < 1:
        return None
    scores = np.zeros(limit + 1)
    raw = command = dynamic = 0.0
    varying = False
    for a, b in runs:
        if cancelled():
            raise InterruptedError
        target = x[a:b]
        gyro = y[a : b + limit]
        raw += float(np.sum((target - gyro[: b - a]) ** 2))
        command += float(np.sum(target**2))
        dynamic += float(np.sum((target - target.mean()) ** 2))
        varying |= bool(np.ptp(target) > 0 and np.ptp(gyro) > 0)
        # Only valid lags are used. Bound FFT workspace even on long flights.
        for start in range(a, b, 16384):
            if cancelled():
                raise InterruptedError
            stop = min(start + 16384, b)
            n = stop - start
            block = y[start : stop + limit]
            size = 1 << (len(block) - 1).bit_length()
            cross = np.fft.irfft(
                np.conj(np.fft.rfft(x[start:stop], size)) * np.fft.rfft(block, size),
                size,
            )
            power = np.r_[0.0, np.cumsum(block**2)]
            scores += power[n:] - power[: limit + 1] - 2 * cross[: limit + 1]
    baseline = sqrt(raw / count)
    if not varying or count < limit or np.ptp(scores) < 1e-8:
        return Timing(count, baseline)
    lag = int(scores.argmin())
    # Direct residual avoids cancellation for a nearly perfect delayed copy.
    error = sum(float(np.sum((x[a:b] - y[a + lag : b + lag]) ** 2)) for a, b in runs)
    if error >= raw:
        error, lag = raw, 0
    return Timing(
        count,
        baseline,
        1000 * lag / hz,
        sqrt(error / count),
        100 * (1 - error / raw) if raw else None,
        lag == limit,
        100 * sqrt(error / command) if command else None,
        sqrt(dynamic / count) < 10,
    )


def band(signal, ranges, hz, cancelled):
    """AE convention: disjoint 128 ms Hann windows, one-sided 80–300 Hz power."""
    if signal is None or hz < 600:
        return None
    n = round(0.128 * hz)
    taper = np.hanning(n)
    freq = np.fft.rfftfreq(n, 1 / hz)
    mask = (freq >= 80) & (freq <= 300)
    weights = np.where(freq[mask] == hz / 2, 1.0, 2.0) / (n * np.sum(taper**2))
    powers: list[float] = []
    for a, b in ranges:
        for j in range(a, b - n + 1, n * 128):
            if cancelled():
                raise InterruptedError
            stop = min(b - (b - j) % n, j + n * 128)
            z = signal[j:stop].reshape(-1, n)
            z = z[np.isfinite(z).all(axis=1)]
            if len(z):
                fft = np.fft.rfft((z - z.mean(axis=1, keepdims=True)) * taper)
                powers.extend(np.sum(abs(fft[:, mask]) ** 2 * weights, axis=1))
    if not powers:
        return None
    mid, high = np.percentile(np.sqrt(powers), [50, 95])
    return Band(len(powers), float(mid), float(high))


def motor_limits(values, ranges, limits):
    low, high = values.get("motorMin"), values.get("motorMax")
    if not limits or low is None or high is None:
        return None
    count = bottom = top = 0
    for a, b in ranges:
        valid = np.isfinite(low[a:b]) & np.isfinite(high[a:b])
        count += int(valid.sum())
        bottom += int(np.sum(valid & (low[a:b] <= limits["min"])))
        top += int(np.sum(valid & (high[a:b] >= limits["max"])))
    return (100 * bottom / count, 100 * top / count) if count else None


def throttle_ranges(gas, ranges):
    """Split continuous mode ranges at the same throttle threshold in both views."""
    return [
        (a + left, a + right)
        for a, b in ranges
        for left, right in intervals(
            np.isfinite(gas[a:b]) & (gas[a:b] >= 15) & (gas[a:b] <= 100)
        )
    ]


def summarize(
    time,
    values,
    index,
    axis,
    ranges,
    hz,
    motors,
    cancelled=lambda: False,
    *,
    excluded=(),
):
    target, gyro, d = (
        values.get(f"{k}[{index}]") for k in ("setpoint", "gyroADC", "axisD")
    )
    if target is None or gyro is None:
        return None
    x, y = target.astype(float), gyro.astype(float)
    runs = [
        (a + l, a + r)
        for a, b in ranges
        for l, r in intervals(np.isfinite(x[a:b]) & np.isfinite(y[a:b]))
    ]
    if not runs:
        return None
    frames = sum(b - a for a, b in runs)
    error = sum(float(np.sum((x[a:b] - y[a:b]) ** 2)) for a, b in runs)
    command = sum(float(np.sum(x[a:b] ** 2)) for a, b in runs)
    effort = None
    if d is not None:
        d = d.astype(float)
        if all(np.isfinite(d[a:b]).all() for a, b in runs):
            effort = sqrt(sum(float(np.sum(d[a:b] ** 2)) for a, b in runs) / frames)
    stops = complete = rebounds = 0
    for event in detect(time, {axis: x}, {}, None, runs, cancelled).events:
        if event.kind != "stop" or (axis, event.anchor) in excluded:
            continue
        stops += 1
        a, b = event.view
        response = measure(
            time[a:b], x[a:b], y[a:b], {}, event.anchor - a, event.direction
        )
        if response and response.complete:
            complete += 1
            rebounds += int(response.rebound)
    return Effort(
        frames,
        sqrt(error / frames),
        100 * sqrt(error / command) if command else None,
        alignment(x, y, runs, hz, cancelled),
        effort,
        band(d, runs, hz, cancelled),
        band(y, runs, hz, cancelled),
        stops,
        complete,
        rebounds,
        motors,
    )
