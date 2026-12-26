"""Closed-loop Bode metrics with no extrapolation across rejected frequencies."""

from dataclasses import dataclass

import numpy as np

from .filtering import group_delay
from .response import Spectrum


@dataclass(frozen=True)
class Bode:
    frequency: np.ndarray
    transfer: np.ndarray
    gain_db: np.ndarray
    phase_deg: np.ndarray
    delay_ms: np.ndarray
    coherence: np.ndarray
    reasons: np.ndarray
    plateau_db: float | None
    cutoff_hz: float | None
    status: str

    @property
    def bands(self):
        edges = np.flatnonzero(
            np.diff(np.isfinite(self.transfer), prepend=False, append=False)
        )
        return tuple((int(a), int(b)) for a, b in edges.reshape(-1, 2))


def bode(f, h, coherence, reasons) -> Bode:
    """Uniform one-sided grid including DC. The plateau uses three positive bins."""
    reasons = np.asarray(reasons, dtype="U32").copy()
    reasons[f <= 0] = "dc"
    reasons[(reasons == "") & (~np.isfinite(h) | (abs(h) <= 1e-12))] = "null"
    valid = reasons == ""
    transfer = np.where(valid, h, np.nan)
    gain = 20 * np.log10(abs(transfer))
    phase = np.full(len(f), np.nan)
    edges = np.flatnonzero(np.diff(valid, prepend=False, append=False))
    for a, b in edges.reshape(-1, 2):
        phase[a:b] = np.rad2deg(np.unwrap(np.angle(transfer[a:b])))
    delay = group_delay(f, transfer)
    plateau = cutoff = None
    status = "plateau"
    if len(f) >= 4 and f[3] <= 12 and valid[1:4].all() and np.ptp(gain[1:4]) <= 1.5:
        plateau = float(np.median(gain[1:4]))
        status = "not_seen"
        for i in range(4, len(f)):
            if not valid[i]:
                if valid[i + 1 :].any():
                    status = "gap"
                break
            if gain[i] <= plateau - 3 < gain[i - 1]:
                weight = (plateau - 3 - gain[i - 1]) / (gain[i] - gain[i - 1])
                cutoff = float(f[i - 1] + weight * (f[i] - f[i - 1]))
                status = ""
                break
    return Bode(
        f, transfer, gain, phase, delay, coherence, reasons, plateau, cutoff, status
    )


def free_bode(s: Spectrum) -> Bode:
    return bode(s.frequency, s.transfer, s.raw_coherence, s.reasons)
