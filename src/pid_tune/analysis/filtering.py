"""Empirical transfer between simultaneous gyro channels on common native windows."""

import re
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from pid_tune import i18n

from ..blackbox.firmware import ADVISOR_FAMILIES
from .noise import Noise
from .response import estimate_transfer

MIN_WINDOWS = 8
MIN_COHERENCE = 0.8
RADIUS = 2


@dataclass(frozen=True)
class FilterResponse:
    rows: np.ndarray
    frequency: np.ndarray
    before: np.ndarray
    after: np.ndarray
    power_ratio_db: np.ndarray
    transfer: np.ndarray
    coherence: np.ndarray
    attenuation_db: np.ndarray
    delay_ms: np.ndarray
    reasons: np.ndarray
    method: str = "gyro-pair-h1-v1"


@dataclass(frozen=True)
class Marker:
    name: str
    low: float
    high: float


def markers(session: dict) -> tuple[Marker, ...]:
    """Only recorded gyro settings. A dynamic range is not a measured cutoff."""
    if session.get("family") not in ADVISOR_FAMILIES | {"3.1.x"}:
        return ()
    settings = session.get("parameters", {})

    def value(key):
        return settings.get(key, {}).get("value")

    result = []

    def add(name, low, high=None):
        if low and 0 < low <= (high if high is not None else low):
            result.append(Marker(name, low, low if high is None else high))

    dynamic = value("gyro_lpf1_dyn_hz") or {}
    if dynamic.get("min"):
        add(i18n.text("Dynamic LPF1"), dynamic["min"], dynamic["max"])
    else:
        add("LPF1", value("gyro_lpf1_static_hz"))
    add("LPF2", value("gyro_lpf2_static_hz"))
    for number, center in (value("gyro_notch_hz") or {}).items():
        if center:
            add(f"Notch {number} centre", center)
            cutoff = (value("gyro_notch_cutoff") or {}).get(number)
            if cutoff and cutoff < center:
                add(
                    (i18n.text("Notch {0} cutoff").format(f"{number}")),
                    cutoff,
                )
    if value("dyn_notch_count") and value("dyn_notch_max_hz"):
        add(
            i18n.text("Dynamic Notch"),
            value("dyn_notch_min_hz"),
            value("dyn_notch_max_hz"),
        )
    if value("rpm_filter_harmonics"):
        add("RPM min.", value("rpm_filter_min_hz"))
    return tuple(result)


def gyro_channels(name: str, session: dict) -> tuple[str, ...]:
    match = re.fullmatch(r"gyro(?:Unfilt|ADC)\[([012])\]", name)
    if not match:
        return ()
    keys = tuple(f"{k}[{match[1]}]" for k in ("gyroUnfilt", "gyroADC"))
    return (
        keys
        if all(session["fields"].get(k, {}).get("unit") == "deg/s" for k in keys)
        else ()
    )


def group_delay(frequency: np.ndarray, transfer: np.ndarray) -> np.ndarray:
    """Least-squares slope on five contiguous, qualified, equally spaced bins."""
    delay = np.full(len(frequency), np.nan)
    edges = np.flatnonzero(np.diff(np.isfinite(transfer), prepend=False, append=False))
    width = 2 * RADIUS + 1
    for a, b in edges.reshape(-1, 2):
        if b - a < width:
            continue
        phase = np.unwrap(np.angle(transfer[a:b]))
        omega = 2 * np.pi * frequency[a : a + width]
        centered = omega - omega.mean()
        delay[a + RADIUS : b - RADIUS] = (
            -1000 * np.correlate(phase, centered, "valid") / (centered @ centered)
        )
    return delay


def compare(
    n: Noise,
    before: np.ndarray,
    after: np.ndarray,
    cancelled: Callable[[], bool] = lambda: False,
) -> FilterResponse:
    """Restrict the selected signal's validated clock grid to finite paired frames."""
    if (
        before.ndim != 1
        or before.shape != after.shape
        or (len(n.starts) and n.starts[-1] + n.size > len(before))
    ):
        raise ValueError(i18n.text("Gyros unaligned on native frames"))
    taper = np.hanning(n.size)
    bins = np.arange(n.size)
    xx = np.zeros_like(n.frequency)
    yy = np.zeros_like(xx)
    xy = np.zeros_like(xx, dtype=complex)
    retained = np.zeros(len(n.starts), dtype=bool)
    for pos in range(0, len(n.starts), 64):
        if cancelled():
            raise InterruptedError
        idx = n.starts[pos : pos + 64, None] + bins
        x, y = before[idx], after[idx]
        valid = np.isfinite(x).all(axis=1) & np.isfinite(y).all(axis=1)
        retained[pos : pos + len(idx)] = valid
        if not valid.any():
            continue
        x, y = x[valid].astype(float), y[valid].astype(float)
        X = np.fft.rfft((x - x.mean(axis=1, keepdims=True)) * taper)
        Y = np.fft.rfft((y - y.mean(axis=1, keepdims=True)) * taper)
        xx += (abs(X) ** 2).sum(axis=0)
        yy += (abs(Y) ** 2).sum(axis=0)
        xy += (X.conj() * Y).sum(axis=0)
    rows = np.flatnonzero(retained)
    scale = np.full(len(xx), 2 / (max(1, len(rows)) * n.rate * (taper @ taper)))
    scale[[0, -1]] *= 0.5
    xx *= scale
    yy *= scale
    xy *= scale
    h, coherence = estimate_transfer(xx, yy, xy)
    energy = np.full_like(xx, np.nan)
    positive = (xx > 0) & (yy > 0)
    energy[positive] = 10 * np.log10(xx[positive] / yy[positive])
    excited = (xx >= max(1e-12, xx.max() * 1e-8)) & (yy >= max(1e-12, yy.max() * 1e-8))
    if len(rows) < MIN_WINDOWS:
        coherence.fill(np.nan)
    coherence[~excited] = np.nan
    reasons = np.select(
        [
            np.full(len(xx), len(rows) < MIN_WINDOWS),
            (n.frequency == 0) | (n.frequency == n.rate / 2),
            ~excited,
            coherence < MIN_COHERENCE,
        ],
        ["few_windows", "edge", "weak", "incoherent"],
        default="",
    )
    h[reasons != ""] = np.nan
    if not len(rows):
        xx.fill(np.nan)
        yy.fill(np.nan)
    return FilterResponse(
        rows,
        n.frequency,
        xx,
        yy,
        energy,
        h,
        coherence,
        -20 * np.log10(abs(h)),
        group_delay(n.frequency, h),
        reasons,
    )
