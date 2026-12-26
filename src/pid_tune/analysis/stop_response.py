"""Time-domain measurements on native samples after a return to neutral."""

from dataclasses import dataclass, field

import numpy as np

from .noise import spectra
from .timeline import intervals


@dataclass(frozen=True)
class Contact:
    motor: str
    side: str
    start_ms: float
    end_ms: float
    minimum: float


@dataclass(frozen=True)
class StopTrace:
    time_ms: np.ndarray
    target: np.ndarray
    gyro: np.ndarray
    motors: dict[str, np.ndarray]
    observed_ms: np.ndarray
    integral: np.ndarray
    end_target: float
    end_gyro: float


@dataclass(frozen=True)
class StopResponse:
    end: str
    duration_ms: float
    command: float | None
    maximum_deg: float
    maximum_ms: float
    return_deg: float
    inverse_dps: float
    inverse_ms: float | None
    target_at_peak: float | None
    opposing_input: bool
    inverse_held: bool
    settled_ms: float | None
    rms: float
    margin: float | None
    contacts: tuple[Contact, ...]
    trace: StopTrace = field(compare=False, repr=False)
    method: str = "acro-stop-v1"

    @property
    def rebound(self):
        return self.inverse_held and not self.opposing_input

    @property
    def complete(self):
        return self.end == "horizon"

    @property
    def overshoot_deg(self):
        return max(0.0, self.return_deg - self.maximum_deg)

    @property
    def simultaneous(self):
        return any(
            a.motor != b.motor and max(a.start_ms, b.start_ms) < min(a.end_ms, b.end_ms)
            for i, a in enumerate(self.contacts)
            for b in self.contacts[i + 1 :]
        )


@dataclass(frozen=True)
class BandChange:
    axis: str
    reason: str
    gyro: tuple[float, float] | None = None
    target: tuple[float, float] | None = None


def _sustained(t, mask):
    """Intervals held for 10 ms, ending at first exit or last observation."""
    for a, b in intervals(mask):
        last = min(b, len(t) - 1)
        if t[last] - t[a] >= 10000:
            yield a, last


def _horizon(t, x, y, boundary):
    end = min(250000, int(t[-1]))
    reason = "horizon" if end == 250000 else boundary
    missing = np.flatnonzero(~np.isfinite(y))
    if len(missing) and t[missing[0]] <= end:
        end = int(t[missing[0] - 1])
        reason = "missing"
    for a, _ in _sustained(t, abs(x) > 40):
        if t[a] <= end:
            return int(t[a]), "command", float(x[a])
        break
    return end, reason, None


def measure(
    time, target, gyro, motors, anchor, direction, boundary="end", *, horizon_us=None
):
    """Inputs are one uninterrupted inspection view. Anchor is local to it."""
    if gyro is None or not np.isfinite(gyro[anchor]):
        return None
    relative = time.astype(np.int64) - int(time[anchor])
    t = relative[anchor:]
    end, reason, command = _horizon(t, target[anchor:], gyro[anchor:], boundary)
    command_at = end if reason == "command" else None
    if horizon_us is not None and horizon_us < end:
        end, reason, command = horizon_us, "common", None
    if end <= 0:
        return None
    last = int(t.searchsorted(end))
    observed = np.r_[t[:last], end]

    def crop(values):
        v = values[anchor:]
        # Use the left limit at a confirmed new command: no post-command sample.
        endpoint = (
            v[last - 1]
            if command_at is not None and t[last] >= command_at
            else np.interp(end, t, v)
        )
        return np.r_[v[:last], endpoint].astype(float)

    y = crop(gyro)
    x = crop(target)
    error = x - y
    dt = np.diff(observed) / 1e6
    integral = np.r_[0.0, np.cumsum(-direction * (error[1:] + error[:-1]) * 0.5 * dt)]
    peak = int(integral.argmax())
    inverse = -direction * y
    i = int(inverse.argmax())
    outside = np.flatnonzero(abs(error) > 20)
    settled = int(outside[-1] + 1) if outside.size else 0
    stable = settled < len(observed) and end - observed[settled] >= 40000
    contacts = []
    margins = []
    for name, values in motors.items():
        signal = crop(values)
        if not np.isfinite(signal).all():
            continue
        for side, distance in (("low", signal), ("high", 100 - signal)):
            margins.append(float(distance.min()))
            for a, b in _sustained(observed, distance <= 2 + 1e-9):
                contacts.append(
                    Contact(
                        name,
                        side,
                        float(observed[a]) / 1000,
                        float(observed[b]) / 1000,
                        float(distance[a : b + 1].min()),
                    )
                )
    trace = StopTrace(
        relative / 1000,
        target.copy(),
        gyro.copy(),
        {k: v.copy() for k, v in motors.items()},
        observed / 1000,
        integral,
        float(x[-1]),
        float(y[-1]),
    )
    return StopResponse(
        reason,
        end / 1000,
        command,
        float(integral[peak]),
        float(observed[peak]) / 1000,
        float(integral[peak] - integral[peak:].min()),
        max(0.0, float(inverse[i])),
        float(observed[i]) / 1000 if inverse[i] > 0 else None,
        float(x[i]) if inverse[i] > 0 else None,
        bool(inverse[i] > 0 and -direction * x[i] >= 20),
        next(_sustained(observed, inverse >= 20), None) is not None,
        float(observed[settled]) / 1000 if stable else None,
        float(np.sqrt(np.trapezoid(error**2, observed / 1e6) / (end / 1e6))),
        min(margins) if motors and len(margins) == 2 * len(motors) else None,
        tuple(sorted(contacts, key=lambda c: c.start_ms)),
        trace,
    )


def band_change(axis, time, command, gyro, anchor, rate):
    """Paired 250 ms Hann windows around a throttle threshold, in (deg/s)²."""
    if not rate or not 180 <= rate <= 100000:
        return BandChange(axis, "nyquist")
    if command is None or gyro is None:
        return BandChange(axis, "missing")
    n = 2 * round(rate / 8)
    if anchor < n or anchor + n > len(time):
        return BandChange(axis, "short")
    ranges = [(anchor - n, anchor), (anchor, anchor + n)]
    powers = []
    for values in (gyro, command):
        spec = spectra(time, values, rate, ranges)
        if spec.rejected_clock:
            return BandChange(axis, "clock")
        if spec.rejected_missing:
            return BandChange(axis, "missing")
        a, b = spec.band(20, 90)
        powers.append((float(a), float(b)))
    return BandChange(axis, "", powers[0], powers[1])
