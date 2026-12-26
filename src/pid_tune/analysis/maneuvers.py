"""Exploratory Acro transitions and grouped spectral influence, separate from Wiener."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from .filtering import group_delay
from .response import RELATIVE_FLOOR, Spectrum, estimate_transfer


@dataclass(frozen=True)
class Maneuver:
    kind: str
    group: int
    first: int
    stop: int
    anchor: int
    at_us: int
    transition_ms: float
    command: float
    rms: float
    transition_error: float
    rebound: float | None
    crossings: int | None
    throttle: float | None
    rpm: float | None
    margin: float | None
    secondary: tuple[tuple[str, float], ...]
    time_ms: np.ndarray
    target: np.ndarray
    gyro: np.ndarray
    x: np.ndarray | None
    y: np.ndarray | None

    @property
    def gas_band(self) -> int:
        if self.throttle is None:
            return -1
        return int(self.throttle >= 30) + int(self.throttle >= 60)


@dataclass(frozen=True)
class Influence:
    frequency: np.ndarray
    groups: np.ndarray
    shares: np.ndarray
    effective: np.ndarray
    coherence: np.ndarray
    deviation: np.ndarray
    reasons: np.ndarray
    accepted: np.ndarray
    delay_ms: np.ndarray
    votes: np.ndarray
    historical: np.ndarray
    method: str = "acro-gestures-v1"


def _transitions(t, x):
    """Stable neutral or strong runs, with hysteresis across the dead band."""
    state = np.where(x >= 100, 1, np.where(x <= -100, -1, np.where(abs(x) <= 20, 0, 2)))
    edges = np.r_[0, np.flatnonzero(np.diff(state)) + 1, len(x)]
    previous = None
    for i in np.flatnonzero(state[edges[:-1]] != 2):
        a, b = int(edges[i]), int(edges[i + 1] - 1)
        sign = state[a]
        if t[b] - t[a] < (10000 if sign else 50000):
            continue
        if previous is not None:
            old, end = previous
            kind = "attack" if not old else "stop" if not sign else "reverse"
            if old != sign and t[a] - t[end] <= (
                120000 if kind == "reverse" else 60000
            ):
                yield kind, end, a
        previous = sign, b


def detect(
    time,
    target,
    gyro,
    pairs,
    first: int,
    spectrum: Spectrum,
    secondary: dict,
    throttle,
    margin,
    motors: Sequence[np.ndarray],
    cancelled: Callable[[], bool] = lambda: False,
) -> tuple[Maneuver, ...]:
    """Only the input triggers events. Pair eligibility and segment boundaries are final."""
    rate = spectrum.rate
    n = spectrum.size // 2
    if n < 16:
        return ()
    taper = np.hanning(n)
    grid = np.arange(n)
    bins = _bins(spectrum)
    results = []
    group = 0
    boundary = -1
    edges = np.flatnonzero(np.diff(pairs, prepend=False, append=False))
    for left, right in edges.reshape(-1, 2):
        if time[right] - time[left] < 60000:
            continue
        if cancelled():
            raise InterruptedError
        run = slice(left, right + 1)
        for kind, start, anchor in _transitions(time[run], target[run]):
            a, b = int(left + start), int(left + anchor)
            lo, hi = max(int(left), b - n // 2), min(int(right) + 1, b + n // 2)
            if a < lo or (kind == "stop" and time[hi - 1] - time[b] < 50000):
                continue
            if cancelled():
                raise InterruptedError
            sl = slice(lo, hi)
            times = time[sl]
            x, y = target[sl], gyro[sl]
            delta = target[b] - target[a]
            direction = np.sign(target[a] if kind == "stop" else target[b])
            energy = (target[a : b + 1] - target[a]) ** 2
            if np.mean(energy) < 20**2:
                continue
            if lo >= boundary:
                group += 1
            boundary = max(boundary, hi)
            peak = direction * np.max(
                direction * (target[lo : a + 1] if kind == "stop" else target[b:hi])
            )
            transition = slice(a, b + 1)
            err = target[transition] - gyro[transition]
            dt = np.diff(time[transition])
            signed = np.sign(delta) * np.dot(dt, err[1:] + err[:-1]) / (2 * dt.sum())
            rebound = crossings = None
            if kind == "stop":
                end = int(time.searchsorted(time[b] + 50000))
                tail = gyro[b : end + 1]
                rebound = float(max(0.0, np.max(-direction * tail)))
                # Hysteresis suppresses tiny sign changes near zero.
                signs = np.sign(tail[abs(tail) >= 5])
                crossings = int(np.count_nonzero(np.diff(signs)))
            gas = None
            if throttle is not None and np.all(
                (throttle[sl] >= 0) & (throttle[sl] <= 100)
            ):
                gas = float(np.mean(throttle[sl]))
            headroom = (
                float(np.min(margin[sl]))
                if margin is not None and np.isfinite(margin[sl]).all()
                else None
            )
            rpm = None
            if motors and all(np.all((v[sl] > 0) & (v[sl] <= 20000)) for v in motors):
                rpm = float(60 * np.mean([v[sl].mean() for v in motors]))
            other = tuple(
                (name, float(abs(v[sl]).max()))
                for name, v in secondary.items()
                if np.isfinite(v[sl]).all()
            )
            fx = fy = None
            if (
                len(x) == n
                and np.max(abs((times - times[0]) * rate / 1e6 - grid)) <= 0.5
            ):
                fx, fy = (np.fft.rfft((v - v.mean()) * taper)[bins] for v in (x, y))
            results.append(
                Maneuver(
                    kind,
                    group,
                    first + lo,
                    first + hi,
                    first + b,
                    int(time[b]),
                    float(time[b] - time[a]) / 1000,
                    float(peak),
                    float(
                        np.sqrt(
                            np.trapezoid((x - y) ** 2, times) / (times[-1] - times[0])
                        )
                    ),
                    float(signed),
                    rebound,
                    crossings,
                    gas,
                    rpm,
                    headroom,
                    other,
                    (times - time[b]) / 1000,
                    x.copy(),
                    y.copy(),
                    fx,
                    fy,
                )
            )
    return tuple(results)


def _bins(s: Spectrum):
    # Half-length windows coincide exactly with the even Welch bins.
    return np.flatnonzero((s.frequency[::2] > 0) & (s.frequency[::2] <= 80))


def influence(events: Sequence[Maneuver], s: Spectrum) -> Influence | None:
    """One mean periodogram per overlapping group. Drop whole groups, not rows."""
    valid = [e for e in events if e.x is not None and e.y is not None]
    if not valid:
        return None
    ids, inverse, counts = np.unique(
        [e.group for e in valid], return_inverse=True, return_counts=True
    )
    x = np.stack([e.x for e in valid if e.x is not None])
    y = np.stack([e.y for e in valid if e.y is not None])

    def grouped(values):
        out = np.zeros((len(ids), values.shape[1]), dtype=values.dtype)
        np.add.at(out, inverse, values)
        return out / counts[:, None]

    xx = grouped(abs(x) ** 2)
    yy = grouped(abs(y) ** 2)
    xy = grouped(x.conj() * y)
    total = xx.sum(0)
    cross = xy.sum(0)
    h, coh = estimate_transfer(total, yy.sum(0), cross)
    shares = np.divide(xx, total, out=np.zeros_like(xx), where=total > 0)
    squares = np.sum(shares**2, axis=0)
    effective = np.divide(1, squares, out=np.zeros_like(total), where=squares > 0)
    residual = total - xx
    keep = (residual > 1e-12 * total) & (abs(h) > 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        change = abs((cross - xy) / residual - h) / abs(h)
    deviation = np.max(np.where(keep, change, np.nan), axis=0)
    coh[(total <= 0) | (yy.sum(0) <= 0)] = np.nan
    if len(ids) < 2:
        coh[:] = np.nan
    reasons = np.select(
        [
            total < max(1e-12, total.max() * RELATIVE_FLOOR),
            np.full(len(total), len(ids) < 3),
            shares.max(0) > 0.5,
            effective < 2.5,
            ~np.isfinite(coh) | (coh < 0.8),
            ~np.isfinite(deviation) | (deviation > 0.15),
        ],
        ["weak", "few", "dominant", "effective", "coherence", "dispersion"],
        default="",
    )
    accepted = reasons == ""
    idx = 2 * _bins(s)
    f = s.frequency[idx]
    return Influence(
        f,
        ids,
        shares,
        effective,
        coh,
        deviation,
        reasons,
        accepted,
        group_delay(f, np.where(accepted, h, np.nan)),
        s.votes[idx],
        s.accepted[idx],
    )
