"""Offline causal identification benchmark. Never used for tuning or tracking."""

from dataclasses import dataclass
from itertools import groupby

import numpy as np

from .response import HORIZON_S, MIN_BAND_HZ, RELATIVE_FLOOR, Step, step_metrics, wiener

PROFILE = "acro-fir-v1"


@dataclass(frozen=True)
class Segment:
    group: int
    first: int
    x: np.ndarray
    y: np.ndarray

    @property
    def role(self):
        return ("fit", "fit", "validation", "test")[self.group % 4]


def partition(axes, rate: float) -> list[list[Segment]]:
    """Transitive overlap across axes, merging duplicate samples only within axis."""
    events = sorted(
        ((m.first, m.stop, i, m) for i, a in enumerate(axes) for m in a.maneuvers),
        key=lambda q: q[:3],
    )
    spans: list[list[Segment]] = [[] for _ in axes]
    group = boundary = -1
    for first, stop, i, m in events:
        if first >= boundary:
            group += 1
        boundary = max(boundary, stop)
        if (
            np.max(
                abs((m.time_ms - m.time_ms[0]) * rate / 1000 - np.arange(stop - first))
            )
            > 0.5
        ):
            continue
        x, y = m.target, m.gyro
        if spans[i]:
            last = spans[i][-1]
            overlap = last.first + len(last.x) - first
            if overlap > 0:
                if overlap >= len(x):
                    continue
                spans[i].pop()
                first = last.first
                x = np.r_[last.x, x[overlap:]]
                y = np.r_[last.y, y[overlap:]]
        spans[i].append(Segment(group, first, x, y))
    return spans


@dataclass(frozen=True)
class Model:
    method: str
    impulse: np.ndarray
    penalty: float
    negative_fraction: float = 0.0


@dataclass(frozen=True)
class Prediction:
    rmse: float
    spread: float
    correlation: float


@dataclass(frozen=True)
class Result:
    model: Model
    rank: int
    support_hz: float
    validation: float
    test: Prediction
    baseline: float
    delay_samples: int
    delayed_rmse: float
    step: Step | None
    sensitivity: tuple[float | None, ...]
    reasons: tuple[str, ...]


def predict(segments, h, warmup):
    """Group-balanced RMS. No convolution across segment boundaries."""
    if len(h) > warmup + 1:
        raise ValueError("Insufficient input history")
    errors = []
    x = []
    residual = []
    for _, group in groupby(
        sorted(segments, key=lambda s: s.group), key=lambda s: s.group
    ):
        e = []
        for s in group:
            yhat = np.convolve(s.x, h)[: len(s.x)]
            e.append((s.y - yhat)[warmup:])
            x.append(s.x[warmup:])
        r = np.concatenate(e)
        residual.append(r)
        errors.append(np.mean(r**2))
    a, b = np.concatenate(x), np.concatenate(residual)
    corr = float(np.corrcoef(a, b)[0, 1]) if min(a.std(), b.std()) > 1e-9 else 0.0
    return Prediction(
        float(np.sqrt(np.mean(errors))), float(np.std(np.sqrt(errors))), corr
    )


def candidates(train, rate):
    """Sufficient statistics computed from training segments alone."""
    horizon = round(rate * HORIZON_S) + 1
    gram = np.zeros((horizon, horizon))
    rhs = np.zeros(horizon)
    n = 2 ** int(np.ceil(np.log2(rate / 4)))
    xx = np.zeros(n // 2 + 1)
    xy = np.zeros_like(xx, dtype=complex)
    taper = np.hanning(n)
    for s in train:
        z = np.lib.stride_tricks.sliding_window_view(s.x, horizon)[:, ::-1].copy()
        gram += z.T @ z
        rhs += z.T @ s.y[horizon - 1 :]
        for j in range(0, len(s.x) - n + 1, n // 2):
            x, y = (np.fft.rfft(v[j : j + n] * taper) for v in (s.x, s.y))
            xx += abs(x) ** 2
            xy += x.conj() * y
    eigen = np.linalg.eigvalsh(gram)
    rank = int(np.sum(eigen > max(1e-9, eigen[-1] * 1e-6)))
    models = []
    for ms in (32, 64, 100):
        size = round(ms * rate / 1000) + 1
        if rank < 4 or size > 16 * rank:
            continue
        d = np.diff(np.eye(size), axis=0)
        scale = gram[:size, :size].trace() / size
        for penalty in (1e-5, 1e-3, 1e-1):
            system = gram[:size, :size] + scale * (
                penalty * (d.T @ d) + 1e-10 * np.eye(size)
            )
            h = np.linalg.solve(system, rhs[:size])
            models.append(Model("fir", h, penalty))
    if xx.max() > 0:
        for reg in (RELATIVE_FLOOR, 10 * RELATIVE_FLOOR):
            circular = np.fft.irfft(xy / (xx + reg * xx.max()))
            energy = circular @ circular
            neg = float(np.sum(circular[n // 2 :] ** 2) / energy) if energy else 0.0
            h = np.diff(wiener(xx, xy, reg)[:horizon], prepend=0.0)
            models.append(Model("wiener", h, reg, neg))
    weak = np.flatnonzero(xx[1:] < max(1e-12, RELATIVE_FLOOR * xx.max()))
    support = (int(weak[0]) if len(weak) else n // 2) * rate / n
    return rank, support, models


METRICS = ("rise_ms", "overshoot_pct", "settling_ms")


def qualify(steps, rank, groups, beats_baseline, support_hz):
    """Per-metric refusal on similarly predictive yet contradictory models."""
    reasons = []
    sensitivity = []
    for key, limit in zip(METRICS, (2.0, 2.0, 5.0), strict=True):
        values = [getattr(s, key) if s else None for s in steps]
        spread = None if None in values else float(np.ptp(values))
        sensitivity.append(spread)
        if groups < 2:
            reason = "few_test_groups"
        elif not beats_baseline:
            reason = "prediction"
        elif rank < 8:
            reason = "rank"
        elif len(steps) < 2:
            reason = "no_comparator"
        elif spread is None:
            reason = "plateau_or_threshold"
        elif support_hz < MIN_BAND_HZ or (
            key != "settling_ms"
            and any(s.rise_ms is None or s.rise_ms * support_hz < 1000 for s in steps)
        ):
            reason = "bandwidth"
        elif spread > limit:
            reason = "sensitivity"
        else:
            reason = ""
        reasons.append(reason)
    return tuple(sensitivity), tuple(reasons)


def benchmark(segments, rate):
    warmup = round(rate * HORIZON_S)
    train, validation, test = (
        [s for s in segments if len(s.x) > warmup and s.role == role]
        for role in ("fit", "validation", "test")
    )
    if not train or not validation or not test:
        return {}
    rank, support, models = candidates(train, rate)
    scores = [predict(validation, m.impulse, warmup).rmse for m in models]

    def metrics(m):
        return step_metrics(
            np.cumsum(np.pad(m.impulse, (0, warmup + 1 - len(m.impulse)))), rate
        )

    baseline = predict(test, np.ones(1), warmup).rmse
    # Select a pure delay using validation only, with the same warmup as the models.
    delays = np.eye(round(0.03 * rate) + 1)
    lag = min(
        range(len(delays)), key=lambda k: predict(validation, delays[k], warmup).rmse
    )
    delayed = predict(test, delays[lag], warmup).rmse
    results = {}
    for method in ("fir", "wiener"):
        ids = [i for i, m in enumerate(models) if m.method == method]
        if not ids:
            continue
        best = min(ids, key=scores.__getitem__)
        model = models[best]
        prediction = predict(test, model.impulse, warmup)
        # Compare near-optimal fits across both methods and the closest
        # alternative within this family, even if the optimum is isolated.
        peers = {i for i, v in enumerate(scores) if v <= 1.05 * scores[best] + 0.5}
        peers.update(sorted(ids, key=scores.__getitem__)[:2])
        spread, reasons = qualify(
            [metrics(models[i]) for i in sorted(peers)],
            rank,
            len({s.group for s in test}),
            prediction.rmse < min(baseline, delayed),
            support,
        )
        results[method] = Result(
            model,
            rank,
            support,
            scores[best],
            prediction,
            baseline,
            lag,
            delayed,
            metrics(model),
            spread,
            reasons,
        )
    return results
