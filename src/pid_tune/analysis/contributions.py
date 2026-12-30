"""Descriptive controller measurements on continuous, filtered native pairs."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Term:
    name: str
    state: str
    duration_us: int = 0
    rms: float | None = None
    peak: float | None = None


@dataclass(frozen=True)
class Span:
    first: int
    stop: int
    start_us: int
    duration_us: int


@dataclass(frozen=True)
class AttackHold:
    span: Span
    error: float
    margin: float


@dataclass(frozen=True)
class Gesture:
    span: Span
    kind: str
    transition_us: int
    delta: float
    error_mean: float
    f_peak: float | None
    d_peak: float | None
    rebound: float | None
    i_delta: float | None
    i_residual: float | None
    hold: AttackHold | None = None


@dataclass(frozen=True)
class Transverse:
    span: Span
    axis: str
    command: float
    primary: float
    secondary: float

    @property
    def ratio(self) -> float | None:
        return self.secondary / self.primary if self.primary >= 50 else None


@dataclass(frozen=True)
class Contributions:
    terms: tuple[Term, ...]
    ff_weight: int | None
    opposition: float | None
    band_power: float | None
    windows: int
    near_limit_us: int | None
    i_limit: float | None
    gestures: tuple[Gesture, ...]
    transverse: tuple[Transverse, ...]
    isolation_available: bool
    simultaneous_us: int
    band_spans: tuple[Span, ...]
    candidate_windows: int
    method: str = "acro-contributions-v1"


def _runs(pairs: np.ndarray):
    """Inclusive endpoints of uninterrupted sample runs."""
    edges = np.flatnonzero(np.diff(pairs, prepend=False, append=False))
    return edges.reshape(-1, 2)


def _mean(values, dt):
    return float(np.dot(values[:-1] + values[1:], dt) / (2 * dt.sum()))


def _rms(values, dt):
    return float(np.sqrt(_mean(values**2, dt)))


def _peak(values):
    return float(values[np.abs(values).argmax()])


def _span(time, first, a, b):
    return Span(
        first + int(a), first + int(b) + 1, int(time[a]), int(time[b] - time[a])
    )


def _term(name, values, dt):
    if values is None:
        return Term(name, "absent")
    finite = np.isfinite(values)
    valid = (dt > 0) & finite[:-1] & finite[1:]
    if not valid.any():
        return Term(name, "invalid")
    samples = values[np.r_[valid, False] | np.r_[False, valid]]
    peak = _peak(samples)
    squares = values**2
    duration = int(dt[valid].sum())
    power = np.sum((squares[:-1] + squares[1:]) * dt, where=valid) / (2 * duration)
    return Term(
        name, "active" if peak else "zero", duration, float(np.sqrt(power)), peak
    )


def _damping(time, gyro, d, dt, rate, first):
    if d is None:
        return None, None, (), 0
    valid = (dt > 0) & np.isfinite(d[:-1]) & np.isfinite(d[1:])
    change = np.diff(gyro)
    moving = valid & (change != 0)
    duration = dt[moving].sum()
    opposition = (
        float(dt[moving & (change * d[1:] < 0)].sum() / duration) if duration else None
    )
    if not rate or not 800 < rate <= 100000:
        return opposition, None, (), 0
    size = round(rate / 4)
    taper = np.hanning(size)
    freq = np.fft.rfftfreq(size, 1 / rate)
    band = (freq >= 100) & (freq <= 400)
    power = 0.0
    spans = []
    candidates = 0
    for a, b in _runs(valid):
        for start in range(a, b + 2 - size, size):
            candidates += 1
            sl = slice(start, start + size)
            clock = (time[sl] - time[start]) * (rate / 1e6)
            if np.max(np.abs(clock - np.arange(size))) > 0.5:
                continue
            x = d[sl]
            power += float(np.sum(abs(np.fft.rfft((x - x.mean()) * taper)[band]) ** 2))
            spans.append(_span(time, first, start, start + size - 1))
    count = len(spans)
    return (
        opposition,
        float(2 * power / (size * np.sum(taper**2) * count)) if count else None,
        tuple(spans),
        candidates,
    )


def _gestures(time, first, target, gyro, pairs, terms, others, margin):
    def hold(a, b, peak):
        # Do not interpret normal lag during the ramp as insufficient feedforward.
        direction = np.sign(target[b] - target[a])
        if (
            peak is None
            or peak * direction <= 0
            or margin is None
            or len(others) != 2
            or abs(error[a]) > 5
        ):
            return None
        start, stop = time.searchsorted([time[b] + 10_000, time[b] + 30_000])
        if stop >= len(time) or stop - start < 3 or not pairs[a:stop].all():
            return None
        window = slice(a, stop + 1)
        plateau = slice(start, stop + 1)
        if (
            np.max(np.diff(time[window])) > 2_500
            or not np.isfinite(margin[window]).all()
            or margin[window].min() <= 0
            or not np.isfinite(terms["F"][window]).all()
            or any(not np.all(np.abs(x[window]) <= 20) for x, _ in others.values())
        ):
            return None
        demand = direction * target[plateau]
        if demand.min() < 90 or np.ptp(demand) > 0.1 * demand.mean():
            return None
        return AttackHold(
            _span(time, first, a, stop),
            float(direction * _mean(error[plateau], np.diff(time[plateau]))),
            float(margin[window].min()),
        )

    error = target - gyro

    def event(kind, a, b, end):
        sl = slice(a, b + 1)

        def peak(name):
            x = terms.get(name)
            return _peak(x[sl]) if x is not None and np.isfinite(x[sl]).all() else None

        i = terms.get("I")
        delta = residual = rebound = None
        if i is not None and np.isfinite(i[sl]).all():
            delta = float(i[b] - i[a])
            if end > b and np.isfinite(i[b : end + 1]).all():
                residual = float(i[end] - i[a])
        if kind == "stop":
            rebound = max(0.0, float(np.max(-np.sign(target[a]) * gyro[b : end + 1])))
        f_peak = peak("F")
        return Gesture(
            _span(time, first, a, end),
            kind,
            int(time[b] - time[a]),
            float(target[b] - target[a]),
            _mean(error[sl], np.diff(time[sl])),
            f_peak,
            peak("D"),
            rebound,
            delta,
            residual,
            hold(a, b, f_peak) if kind == "attack" else None,
        )

    # Hysteresis: alternate between neutral and strong commands. A stop
    # requires a full neutral observation period before reporting rebound.
    magnitude = abs(target)
    for left, right in _runs(pairs):
        x = magnitude[left : right + 1]
        marks = np.flatnonzero((x <= 20) | (x >= 100)) + left
        strong = magnitude[marks] >= 100
        for j in np.flatnonzero(np.diff(strong)):
            a, b = marks[j : j + 2]
            if time[b] - time[a] > 60000:
                continue
            if strong[j]:
                end = time.searchsorted(time[b] + 50000)
                if end <= right and np.all(magnitude[b : end + 1] <= 20):
                    yield event("stop", a, b, end)
            else:
                yield event("attack", a, b, b)
    for sign in (-1, 1):
        persistent = sign * error >= 5
        for a, b in _runs(pairs & persistent[:-1] & persistent[1:]):
            if time[b] - time[a] < 50000:
                continue
            end = time.searchsorted(time[b] + 100000)
            if end >= len(time) or not pairs[b:end].all():
                end = b
            yield event("drift", a, b, end)


def contributions(
    time: np.ndarray,
    first: int,
    target: np.ndarray,
    gyro: np.ndarray,
    pairs: np.ndarray,
    terms: dict[str, np.ndarray],
    others: dict[str, tuple[np.ndarray, np.ndarray]],
    rate: float | None,
    ff_weight: int | None,
    i_limit: float | None = None,
    margin: np.ndarray | None = None,
) -> Contributions:
    dt = np.where(pairs, np.diff(time), 0)
    summary = tuple(_term(k, terms.get(k), dt) for k in "PIDF")
    opposition, power, band_spans, candidates = _damping(
        time, gyro, terms.get("D"), dt, rate, first
    )
    near = None
    if i_limit and i_limit > 0 and summary[1].duration_us:
        x = terms["I"]
        at_limit = np.isfinite(x) & (abs(x) >= 0.95 * i_limit)
        near = int(dt[at_limit[:-1] & at_limit[1:]].sum())
    gestures = tuple(
        sorted(
            _gestures(time, first, target, gyro, pairs, terms, others, margin),
            key=lambda g: g.span.first,
        )
    )
    transverse = []
    simultaneous = 0
    available = len(others) == 2
    if available:
        amp = abs(target)
        strong = amp >= 100
        isolated = strong.copy()
        for command, _ in others.values():
            strong &= np.isfinite(command)
            isolated &= abs(command) <= 0.2 * amp
        dominant = pairs & isolated[:-1] & isolated[1:]
        simultaneous = int(dt[strong[:-1] & strong[1:] & ~dominant].sum())
        for a, b in _runs(dominant):
            if time[b] - time[a] < 50000:
                continue
            sl = slice(a, b + 1)
            duration = dt[a:b]
            primary = _rms(gyro[sl], duration)
            for axis, (command, response) in others.items():
                if np.isfinite(response[sl]).all():
                    transverse.append(
                        Transverse(
                            _span(time, first, a, b),
                            axis,
                            _rms(command[sl], duration),
                            primary,
                            _rms(response[sl], duration),
                        )
                    )
    return Contributions(
        summary,
        ff_weight,
        opposition,
        power,
        len(band_spans),
        near,
        i_limit,
        gestures,
        tuple(transverse),
        available,
        simultaneous,
        band_spans,
        candidates,
    )
