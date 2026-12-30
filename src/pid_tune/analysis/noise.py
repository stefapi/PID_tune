"""One-sided, calibrated spectra on a fixed grid of native flight windows."""

import itertools
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from pid_tune import i18n


@dataclass(frozen=True)
class Noise:
    rate: float
    size: int
    starts: np.ndarray
    centers_us: np.ndarray
    segments: np.ndarray
    frequency: np.ndarray
    amplitude: np.ndarray
    psd: np.ndarray
    rejected_clock: int
    rejected_missing: int
    method: str = "hann-noise-v1"

    @property
    def resolution(self):
        return self.rate / self.size

    def band(self, low: float, high: float) -> np.ndarray:
        """Mean square per window, integrating bins by their center frequency."""
        if not 0 <= low < high <= self.rate / 2:
            raise ValueError(
                i18n.text("Off-limit band · Nyquist {0} Hz").format(
                    f"{self.rate / 2:.2f}"
                )
            )
        left = self.frequency.searchsorted(low)
        right = self.frequency.searchsorted(high, side="right")
        if left == right:
            raise ValueError(i18n.text("No frequency in this band"))
        return self.psd[:, left:right].sum(axis=1) * self.resolution

    def local(self, frames: int, low: float, high: float) -> np.ndarray:
        # Hold each estimate over the middle hop only. Missing windows stay empty.
        values = self.band(low, high)
        out = np.full(frames, np.nan)
        for start, value in zip(self.starts, values, strict=True):
            left = start + self.size // 4
            out[left : left + self.size // 2] = value
        return out


def spectra(
    time: np.ndarray,
    values: np.ndarray,
    rate: float,
    ranges: list[tuple[int, int]],
    first: int = 0,
    stop: int | None = None,
    cancelled: Callable[[], bool] = lambda: False,
) -> Noise:
    """Ranges are ordered, disjoint, half-open. Anchor hops at each segment start."""
    stop = len(time) if stop is None else stop
    if not np.isfinite(rate) or not 32 <= rate <= 100000:
        raise ValueError(i18n.text("Invalid spectral sample rate"))
    if (
        time.ndim != 1
        or time.shape != values.shape
        or not 0 <= first <= stop <= len(time)
    ):
        raise ValueError(i18n.text("Invalid spectral selection"))
    hop = round(rate / 8)
    size = 2 * hop
    freq = np.fft.rfftfreq(size, 1 / rate)
    freq[-1] = rate / 2
    taper = np.hanning(size)
    factor = np.full(len(freq), 2.0)
    factor[[0, -1]] = 1
    amp_scale = factor / taper.sum()
    psd_scale = factor / (rate * np.sum(taper**2))
    candidates: list[int] = []
    ids = []
    previous = 0
    for segment, (a, b) in enumerate(ranges):
        if not previous <= a <= b <= len(time):
            raise ValueError(i18n.text("Invalid spectral segments"))
        previous = b
        left = a + max(0, (first - a + hop - 1) // hop) * hop
        block = range(left, min(b, stop) - size + 1, hop)
        candidates.extend(block)
        ids.extend([segment] * len(block))
    starts = np.asarray(candidates, dtype=np.int64)
    segments = np.asarray(ids, dtype=np.int64)
    grid = np.arange(size)
    amp = np.zeros_like(freq)
    power = np.empty((len(starts), len(freq)))
    retained = np.zeros(len(starts), dtype=bool)
    missing = clock = count = 0
    for pos in range(0, len(starts), 64):
        if cancelled():
            raise InterruptedError
        idx = starts[pos : pos + 64, None] + grid
        times = time[idx].astype(np.float64)
        x = values[idx].astype(np.float64)
        regular = np.all(np.diff(times, axis=1) > 0, axis=1) & (
            np.max(abs((times - times[:, :1]) * (rate / 1e6) - grid), axis=1) <= 0.5
        )
        valid = regular & np.isfinite(x).all(axis=1)
        clock += int((~regular).sum())
        missing += int((regular & ~valid).sum())
        retained[pos : pos + len(idx)] = valid
        x = x[valid]
        if len(x):
            x -= x.mean(axis=1, keepdims=True)
            magnitude = abs(np.fft.rfft(x * taper))
            amp += magnitude.sum(axis=0) * amp_scale
            power[count : count + len(x)] = magnitude**2 * psd_scale
            count += len(x)
    starts = starts[retained]
    power.resize((count, len(freq)), refcheck=False)
    return Noise(
        rate,
        size,
        starts,
        time[starts + hop],
        segments[retained],
        freq,
        amp / count if count else np.full_like(freq, np.nan),
        power,
        clock,
        missing,
    )


def segments(session: dict) -> list[tuple[int, int]]:
    """Also split at clock interruptions even when the flight mode is unchanged."""
    edges = {0, session["frames"]}
    for item in session.get("flight_segments", []):
        edges.update((item["start"], item["end"]))
    edges.update(item["frame"] for item in session.get("interruptions", []))
    boundaries = sorted(edges)
    return list(itertools.pairwise(boundaries))


def analyze(data, name: str, first: int, stop: int, cancelled=lambda: False) -> Noise:
    if name not in data.values:
        raise ValueError(i18n.text("Signal missing from this session"))
    s = data.session
    if (
        not data.by_time
        or not s["capabilities"]["clock_valid"]
        or not s.get("measured_hz")
    ):
        raise ValueError(i18n.text("Clock or sample rate unavailable"))
    return spectra(
        data.time,
        data.values[name],
        s["measured_hz"],
        segments(s),
        first,
        stop,
        cancelled,
    )
