"""Condition spectral windows on independently recorded throttle and motor speed."""

import re
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from pid_tune import i18n

from .capabilities import erpm_scale, pole_pairs
from .noise import Noise


@dataclass(frozen=True)
class Conditions:
    throttle: np.ndarray | None
    electrical: dict[str, np.ndarray]
    poles: int | None
    reason: str = ""


@dataclass(frozen=True)
class Map:
    mode: str
    edges: np.ndarray
    psd: np.ndarray
    members: tuple[np.ndarray, ...]
    rotation: np.ndarray
    coverage: np.ndarray

    def harmonic(self, rank: int, nyquist: float) -> np.ndarray:
        if rank < 1:
            raise ValueError(i18n.text("Invalid", context="regimes"))
        hz = self.rotation * rank
        return np.where(hz <= nyquist, hz, np.nan)


@dataclass(frozen=True)
class Peak:
    rank: int  # 0 denotes a stationary feature.
    groups: np.ndarray
    bins: np.ndarray
    eligible: int
    width_hz: float
    density: float
    amplitude: float
    prominence_db: float


def channels(session: dict) -> list[str]:
    names = [k for k in session["fields"] if re.fullmatch(r"eRPM\[\d+\]", k)]
    if session["capabilities"]["mixer_throttle"]:
        names.append("setpoint[3]")
    return names


def conditions(
    n: Noise,
    session: dict,
    values: dict[str, np.ndarray],
    cancelled: Callable[[], bool] = lambda: False,
) -> Conditions:
    params = session.get("parameters", {})
    poles = session.get("rpm_poles") or params.get("motor_poles", {}).get("value")
    scale = erpm_scale(session.get("family"), session.get("parameters", {}))
    gas = None
    motors = {}
    reason = ""
    for name in channels(session):
        throttle = name == "setpoint[3]"
        if not throttle and (
            not scale or session["fields"][name]["unit"] != "raw_eRPM"
        ):
            reason = i18n.text("Unknown ERPM scale for this source.")
            continue
        if not throttle and params.get("dshot_bidir", {}).get("value") == 0:
            reason = i18n.text("Two-way DShot disabled in the log.")
            continue
        averaged = np.full(len(n.starts), np.nan)
        for start in range(0, len(n.starts), 128):
            if cancelled():
                raise InterruptedError
            frame = n.starts[start : start + 128, None] + np.arange(n.size)
            block = values[name][frame].astype(float)
            if throttle:
                valid = (block >= 0) & (block <= 100)
            else:
                block *= scale
                valid = (block > 0) & (block <= 1_200_000)
            ok = valid.all(axis=1)
            averaged[start + np.flatnonzero(ok)] = block[ok].mean(axis=1)
        if throttle:
            gas = averaged
        else:
            motors[name] = averaged
    if not motors and not reason:
        reason = i18n.text("No registered ERPM field.")
    return Conditions(gas, motors, poles, reason)


def regime_map(
    n: Noise,
    source: Conditions,
    mode: str,
    motor: str = "",
    local_poles: int | None = None,
) -> Map:
    electrical = source.electrical.get(motor)
    poles = source.poles if source.poles is not None else local_poles
    rpm = (
        electrical / pole_pairs(poles)
        if electrical is not None and poles is not None
        else None
    )
    if mode == "gas":
        values = source.throttle
        if values is None:
            raise ValueError(i18n.text("Mixer throttle unavailable."))
        edges = np.linspace(0, 100, 41)
    elif mode in ("rpm", "electrical"):
        if electrical is None:
            raise ValueError(source.reason or i18n.text("Motor not available"))
        values = rpm if mode == "rpm" else electrical
        if values is None:
            raise ValueError(i18n.text("Number of poles unknown."))
        if not np.isfinite(values).any():
            raise ValueError(i18n.text("No valid telemetry window."))
        base = 1000 if mode == "rpm" else 5000
        step = base * max(1, int(np.ceil(np.nanmax(values) / (60 * base))))
        edges = np.arange(0, np.ceil(np.nanmax(values) / step) + 1) * step
    else:
        raise ValueError(i18n.text("Unknown mode"))
    if not np.isfinite(values).any():
        raise ValueError(i18n.text("No valid window for this card."))
    groups = len(edges) - 1
    ids = np.minimum(edges.searchsorted(values, side="right") - 1, groups - 1)
    ids[~np.isfinite(values)] = -1
    members = tuple(np.flatnonzero(ids == i) for i in range(groups))
    psd = np.full((groups, len(n.frequency)), np.nan)
    rotation = np.full(groups, np.nan)
    coverage = np.zeros(groups, dtype=int)
    for i, rows in enumerate(members):
        if not len(rows):
            continue
        psd[i] = n.psd[rows].mean(axis=0)
        if rpm is not None and mode != "electrical":
            valid = rpm[rows]
            valid = valid[np.isfinite(valid)]
            coverage[i] = len(valid)
            if len(valid):
                rotation[i] = valid.mean() / 60
    return Map(mode, edges, psd, members, rotation, coverage)


def persistent_peaks(grid: Map, frequency: np.ndarray) -> list[Peak]:
    """Exploratory ridge recurrence across distinct populated speed classes."""
    occupied = np.flatnonzero(np.isfinite(grid.psd[:, 0]))
    if len(occupied) < 4 or len(frequency) < 32:
        return []
    df = frequency[1]
    # All tested peaks are interior bins. Convert their mean density to
    # the quadratic mean of Hann-corrected single-sided peak amplitudes.
    taper = np.hanning(2 * (len(frequency) - 1))
    amplitude_factor = np.sqrt(4 * frequency[-1] * np.sum(taper**2)) / taper.sum()
    power = grid.psd[occupied]
    local = np.lib.stride_tricks.sliding_window_view(power, 31, axis=1)
    floor = np.median(
        np.concatenate([local[:, :, :10], local[:, :, -10:]], axis=2), axis=2
    )
    ratio = power[:, 15:-15] / np.maximum(floor, 1e-30)
    peaks = (
        (ratio >= 10**0.6)
        & (power[:, 15:-15] > power[:, 14:-16])
        & (power[:, 15:-15] >= power[:, 16:-14])
    )
    out = []

    def record(rank, rows, cols, total):
        if len(rows) < max(4, int(np.ceil(total * 0.5))):
            return
        widths = []
        for r, k in zip(rows, cols, strict=True):
            left = right = k
            half = power[r, k] / 2
            while left > 0 and power[r, left - 1] >= half:
                left -= 1
            while right + 1 < len(frequency) and power[r, right + 1] >= half:
                right += 1
            widths.append((right - left + 1) * df)
        out.append(
            Peak(
                rank,
                occupied[rows],
                cols,
                total,
                float(np.median(widths)),
                float(np.median(power[rows, cols])),
                float(np.median(np.sqrt(power[rows, cols])) * amplitude_factor),
                float(10 * np.log10(np.median(ratio[rows, cols - 15]))),
            )
        )

    # Require actual speed variation; throttle bins alone cannot establish tracking.
    if grid.mode == "rpm":
        for rank in (1, 2, 3):
            expected = grid.harmonic(rank, frequency[-1])[occupied]
            eligible = (
                np.isfinite(expected)
                & (expected >= frequency[15])
                & (expected <= frequency[-16])
            )
            match = peaks & (
                abs(frequency[None, 15:-15] - expected[:, None])
                <= np.maximum(2 * df, 0.04 * expected[:, None])
            )
            rows = np.flatnonzero(eligible & match.any(axis=1))
            if len(rows) < 4 or np.ptp(expected[rows]) < 6 * df:
                continue
            cols = np.argmax(np.where(match, ratio, 0)[rows], axis=1) + 15
            if np.ptp(cols) >= 4:
                record(rank, rows, cols, int(eligible.sum()))
    # Merge neighboring bins of the same stationary ridge.
    support = np.zeros_like(peaks)
    for shift in (-1, 0, 1):
        a, b = max(0, shift), peaks.shape[1] + min(0, shift)
        support[:, a:b] |= peaks[:, a - shift : b - shift]
    taken: list[int] = []
    for center in np.argsort(-support.sum(axis=0)):
        rows = np.flatnonzero(support[:, center])
        if len(rows) < max(4, len(occupied) * 0.5):
            break
        if any(abs(int(center) - k) <= 2 for k in taken):
            continue
        left = max(0, int(center) - 1)
        section = slice(left, int(center) + 2)
        cols = (
            np.where(peaks[rows, section], ratio[rows, section], 0).argmax(axis=1)
            + left
            + 15
        )
        record(0, rows, cols, len(occupied))
        taken.append(int(center))
    return out
