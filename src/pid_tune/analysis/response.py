"""Exploratory closed-loop tracking from simultaneous setpoint and gyro samples."""

from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from math import ceil, log2

import numpy as np

from pid_tune import i18n

MIN_WINDOWS = 12
HORIZON_S = 0.1
MIN_BAND_HZ = 80
RELATIVE_FLOOR = 1e-5


@dataclass(frozen=True)
class Region:
    """Half-open bounds on the native frequency grid. Empty reason means accepted."""

    start: int
    stop: int
    reason: str


@dataclass(frozen=True)
class Spectrum:
    rate: float
    size: int
    starts: np.ndarray
    rejected_clock: int
    frequency: np.ndarray
    input_psd: np.ndarray
    transfer: np.ndarray
    coherence: np.ndarray
    raw_coherence: np.ndarray
    votes: np.ndarray
    accepted: np.ndarray
    reasons: np.ndarray
    # Unmasked spectra are retained for Wiener, never inverted from the plotted bins.
    cross: np.ndarray
    block_input: np.ndarray
    block_cross: np.ndarray

    @property
    def regions(self) -> tuple[Region, ...]:
        """Keep isolated bins, split rejected ranges on each reason change."""
        edges = np.r_[
            0,
            np.flatnonzero(self.reasons[1:] != self.reasons[:-1]) + 1,
            len(self.frequency),
        ]
        return tuple(
            Region(int(a), int(b), str(self.reasons[a])) for a, b in pairwise(edges)
        )

    @property
    def first_gap(self) -> int | None:
        missing = np.flatnonzero(~self.accepted)
        return int(missing[0]) if len(missing) else None

    @property
    def continuous_hz(self) -> float | None:
        gap = self.first_gap
        if gap == 0:
            return None
        return float(self.frequency[-1 if gap is None else gap - 1])

    @property
    def covered_seconds(self) -> float:
        """Nominal sample duration, excluding gaps and counting overlap once."""
        if not len(self.starts):
            return 0.0
        return (
            float(self.size + np.minimum(self.size, np.diff(self.starts)).sum())
            / self.rate
        )


@dataclass(frozen=True)
class Step:
    plateau: float
    rise_ms: float | None
    overshoot_pct: float
    settling_ms: float | None


@dataclass(frozen=True)
class Response:
    spectrum: Spectrum
    refusal: str = ""
    step: Step | None = None
    curve: np.ndarray | None = None
    blocks: np.ndarray | None = None
    method: str = "welch-wiener-v1"


def estimate_transfer(xx, yy, xy):
    gain = np.divide(xy, xx, out=np.full_like(xy, np.nan), where=xx > 0)
    coherence = np.divide(
        abs(xy) ** 2, xx * yy, out=np.zeros_like(xx), where=(xx * yy) > 0
    )
    return gain, np.clip(coherence, 0, 1)


def welch(
    time: np.ndarray,
    target: np.ndarray,
    gyro: np.ndarray,
    pairs: np.ndarray,
    rate: float,
    first: int = 0,
    cancelled: Callable[[], bool] = lambda: False,
) -> Spectrum:
    """Hann, 50% overlap. A false pair forbids crossing that sample boundary."""
    if not np.isfinite(rate) or not 1 <= rate <= 100000:
        raise ValueError(i18n.text("Invalid spectral sample rate"))
    if (
        target.ndim != 1
        or time.shape != target.shape
        or gyro.shape != target.shape
        or pairs.shape != (len(time) - 1,)
    ):
        raise ValueError(i18n.text("Incompatible dimensions"))
    n = max(8, 2 ** ceil(log2(rate / 2)))
    valid = np.isfinite(target) & np.isfinite(gyro)
    edges = np.flatnonzero(
        np.diff(pairs & valid[1:] & valid[:-1], prepend=False, append=False)
    )
    starts = np.array(
        [
            i
            for left, right in edges.reshape(-1, 2)
            for i in range(left, right + 2 - n, n // 2)
        ],
        dtype=np.int64,
    )
    # Reject windows with accumulated clock drift greater than half a sample.
    grid = np.arange(n)
    keep = []
    for i in starts:
        if cancelled():
            raise InterruptedError
        times = time[i : i + n]
        if (
            np.all(np.diff(times) > 0)
            and np.max(np.abs((times - times[0]) * (rate / 1e6) - grid)) <= 0.5
        ):
            keep.append(i)
    rejected = len(starts) - len(keep)
    starts = np.asarray(keep, dtype=np.int64)
    return window_spectrum(target, gyro, starts, n, rate, first, rejected, cancelled)


def window_spectrum(
    target, gyro, starts, n, rate, first, rejected, cancelled
) -> Spectrum:
    """Recompute all four votes from already clock-qualified window starts."""
    grid = np.arange(n)
    freq = np.fft.rfftfreq(n, 1 / rate)
    taper = np.hanning(n)
    factor = np.full(len(freq), 2 / (rate * np.sum(taper**2)))
    factor[[0, -1]] *= 0.5
    xx = np.zeros((4, len(freq)))
    yy = np.zeros_like(xx)
    xy = np.zeros_like(xx, dtype=complex)
    counts = np.zeros(4, dtype=int)
    for k, block in enumerate(np.array_split(starts, 4)):
        counts[k] = len(block)
        for pos in range(0, len(block), 64):
            if cancelled():
                raise InterruptedError
            idx = block[pos : pos + 64, None] + grid
            x = np.fft.rfft(target[idx] * taper)
            y = np.fft.rfft(gyro[idx] * taper)
            xx[k] += np.sum(abs(x) ** 2, axis=0) * factor
            yy[k] += np.sum(abs(y) ** 2, axis=0) * factor
            xy[k] += np.sum(x.conj() * y, axis=0) * factor
    total = max(1, len(starts))
    power = xx.sum(0) / total
    cross = xy.sum(0) / total
    output = yy.sum(0) / total
    h, coh = estimate_transfer(power, output, cross)
    # A single periodogram trivially gives unity. A silent channel is undefined.
    raw_coherence = np.where(
        (len(starts) >= 2) & (power > 0) & (output > 0), coh, np.nan
    )
    local, quality = estimate_transfer(xx, yy, xy)
    scale = np.maximum(1, counts[:, None])
    xx /= scale
    xy /= scale
    floor = max(1e-12, float(power.max()) * RELATIVE_FLOOR)
    votes = (
        (counts[:, None] >= 2)
        & (xx >= floor)
        & (quality >= 0.7)
        & (abs(local - h) <= 0.15 * abs(h))
    ).sum(0)
    reasons = np.select(
        [
            np.full(len(freq), len(starts) < MIN_WINDOWS),
            power < floor,
            coh < 0.8,
            votes < 3,
        ],
        ["few_windows", "weak_input", "low_coherence", "unstable"],
        default="",
    )
    accepted = reasons == ""
    return Spectrum(
        rate,
        n,
        starts + first,
        rejected,
        freq,
        power,
        np.where(accepted, h, np.nan),
        np.where(accepted, coh, np.nan),
        raw_coherence,
        votes,
        accepted,
        reasons,
        cross,
        xx,
        xy,
    )


def wiener(
    power: np.ndarray, cross: np.ndarray, regularization: float = RELATIVE_FLOOR
) -> np.ndarray:
    """Causal half of the regularized impulse response, integrated to a unit step."""
    if (
        power.shape != cross.shape
        or power.ndim != 1
        or len(power) < 3
        or not np.isfinite(regularization)
        or regularization <= 0
    ):
        raise ValueError(i18n.text("Invalid spectrum or regularization"))
    if (
        not np.all(np.isfinite(power) & np.isfinite(cross) & (power >= 0))
        or power.max() <= 0
    ):
        raise ValueError(i18n.text("Untapped spectrum"))
    impulse = np.fft.irfft(cross / (power + regularization * power.max()))
    return np.cumsum(impulse[: len(impulse) // 2])


def step_metrics(curve: np.ndarray, rate: float) -> Step | None:
    """Thresholds relative to the measured tail. No extrapolation beyond the horizon."""
    if (
        not np.isfinite(rate)
        or rate <= 0
        or len(curve) < max(8, ceil(0.05 * rate))
        or not np.isfinite(curve).all()
    ):
        return None
    tail = curve[-(len(curve) // 4) :]
    plateau = float(np.median(tail))
    if plateau <= 1e-6 or np.max(abs(tail - plateau)) > 0.02 * plateau:
        return None
    normalized = curve / plateau

    def crossing(level: float) -> float | None:
        hits = np.flatnonzero(normalized >= level)
        if not len(hits) or hits[0] == 0:
            return None
        i = int(hits[0])
        return float(
            i - 1 + (level - normalized[i - 1]) / (normalized[i] - normalized[i - 1])
        )

    a, b = crossing(0.1), crossing(0.9)
    rise = None if a is None or b is None else 1000 * (b - a) / rate
    outside = np.flatnonzero(abs(normalized - 1) > 0.02)
    stable = int(outside[-1] + 1) if len(outside) else 0
    settling = (
        1000 * stable / rate if len(curve) - stable >= ceil(0.02 * rate) else None
    )
    return Step(plateau, rise, float(max(0, normalized.max() - 1) * 100), settling)


def reconstruct(s: Spectrum) -> Response:
    """Require continuous repeatable excitation before reporting any step figures."""
    if len(s.starts) < MIN_WINDOWS:
        return Response(s, "few_windows")
    if not np.any(s.input_psd[1:] > 1e-12):
        return Response(s, "weak_input")
    if not s.accepted[0] or s.transfer[0].real <= 0:
        return Response(s, "dc")
    bandwidth = s.continuous_hz
    if bandwidth is None or bandwidth < MIN_BAND_HZ:
        return Response(s, "bandwidth")
    horizon = round(HORIZON_S * s.rate) + 1
    curve = wiener(s.input_psd, s.cross)[:horizon]
    stats = step_metrics(curve, s.rate)
    if stats is None or abs(stats.plateau - s.transfer[0].real) > 0.1 * stats.plateau:
        return Response(s, "plateau")
    if stats.rise_ms is None:
        return Response(s, "threshold")
    if bandwidth * stats.rise_ms < 1000:
        return Response(s, "bandwidth")
    # A marginally excited upper band can make the inferred peak depend on
    # the regularization rather than the measured transfer.
    stronger = wiener(s.input_psd, s.cross, 10 * RELATIVE_FLOOR)[:horizon]
    if np.max(abs(stronger - curve)) > 0.05 * stats.plateau:
        return Response(s, "regularization")
    if not np.all(s.block_input.max(axis=1) > 0):
        return Response(s, "dispersion")
    blocks = np.array(
        [
            wiener(xx, xy)[:horizon]
            for xx, xy in zip(s.block_input, s.block_cross, strict=True)
        ]
    )
    if np.max(abs(blocks - curve)) > 0.15 * stats.plateau:
        return Response(s, "dispersion")
    return Response(s, step=stats, curve=curve, blocks=blocks)


def common_transfer(*spectra: Spectrum) -> tuple[np.ndarray, np.ndarray]:
    """Return exact common frequencies and complex H per input, without interpolation."""
    if not spectra:
        raise ValueError(i18n.text("No spectrum to compare"))
    common = spectra[0].frequency
    for s in spectra:
        valid = s.accepted & np.isfinite(s.transfer)
        common = np.intersect1d(common, s.frequency[valid], assume_unique=True)
    return common, np.stack(
        [s.transfer[s.frequency.searchsorted(common)] for s in spectra]
    )
