"""Offline static PT comparisons. Simulation outputs never enter session facts."""

from dataclasses import dataclass, replace
from math import ceil, log

import numpy as np

from pid_tune import i18n

from .chain import LEGACY, MODERN, PT_CORRECTION, Stage, chain
from .noise import segments


@dataclass(frozen=True)
class Trial:
    reference: Stage
    variant: Stage
    low: int
    high: int
    method: str = "static-pt-v1"


@dataclass(frozen=True)
class Replay:
    windows: int
    warmup: int
    power: tuple[float, float]
    derivative: tuple[float, float] | None


def trial(
    session: dict, key: str, kind: str, cutoff: int, low: int, high: int
) -> Trial:
    model = chain(session)
    source = next((s for s in model.stages if s.key == key), None)
    if (
        not source
        or not source.modeled
        or not source.rate
        or not 32 <= source.rate <= 100000
    ):
        raise ValueError(i18n.text("Unmodelled stage or invalid rate"))
    if (
        type(cutoff) is not int
        or kind not in PT_CORRECTION
        or not 0 < cutoff < source.rate / 2
    ):
        raise ValueError(
            i18n.text("Select a PT filter and a positive integer cutoff below Nyquist")
        )
    if model.layout is LEGACY and (kind != "PT1" or cutoff > 255):
        raise ValueError(i18n.text("Historical revision · PT1 up to 255 Hz"))
    if (
        type(low) is not int
        or type(high) is not int
        or not 0 <= low < high <= source.rate / 2
    ):
        raise ValueError(i18n.text("Invalid band · respect Nyquist"))
    return Trial(
        source,
        replace(source, kind=kind, cutoff=cutoff, setting=f"{cutoff} Hz"),
        low,
        high,
    )


def pole(stage: Stage) -> float:
    if not stage.modeled or not stage.cutoff or not stage.rate:
        raise ValueError(i18n.text("Unmodelled stage"))
    p = 1 / (1 + 2 * np.pi * PT_CORRECTION[stage.kind] * stage.cutoff / stage.rate)
    if not 0 < p < 1:
        raise ValueError(i18n.text("Unstable pole"))
    return p


def theoretical(stage: Stage, hz: np.ndarray):
    p = pole(stage)
    assert stage.rate is not None
    h = stage.transfer(hz)
    omega = 2 * np.pi * hz / stage.rate
    cosine = np.cos(omega)
    delay = (
        1000
        * int(stage.kind[-1])
        * p
        * (cosine - p)
        / (stage.rate * (1 - 2 * p * cosine + p * p))
    )
    return (
        np.maximum(0, -20 * np.log10(abs(h))),
        -int(stage.kind[-1])
        * np.rad2deg(np.arctan2(p * np.sin(omega), 1 - p * cosine)),
        delay,
    )


def attenuation(stage: Stage, low: int, high: int) -> float:
    """Uniform input spectral density. Midpoint integration in linear power."""
    hz = low + (np.arange(4096) + 0.5) * (high - low) / 4096
    return float(-10 * np.log10(np.mean(abs(stage.transfer(hz)) ** 2)))


def inlet(session: dict, stage: Stage, axis: int) -> str:
    model = chain(session)
    if model.layout is not MODERN or stage not in model.stages or not stage.modeled:
        raise ValueError(i18n.text("Input to this stage has not been verified"))
    nominal = session.get("nominal_hz")
    measured = session.get("measured_hz")
    if not nominal or nominal != stage.rate:
        raise ValueError(
            i18n.text(
                "Sample rate ({0} Hz) incompatible with the filter stage ({1} Hz)"
            ).format(
                f"{nominal or i18n.text('unknown', context='trial')}", f"{stage.rate:g}"
            )
        )
    if (
        not session.get("capabilities", {}).get("clock_valid")
        or not measured
        or not abs(measured / nominal - 1) < 0.01
    ):
        raise ValueError(i18n.text("Incompatible clock or measured speed"))
    if stage.key.startswith("dterm"):
        # gyroADC is the D input only until the first enabled D filter.
        upstream = model.stages[len(MODERN.gyro) : model.stages.index(stage)]
        name = "gyroADC"
    else:
        if session["parameters"].get("pid_process_denom", {}).get("value") != 1:
            raise ValueError(i18n.text("Intermediate gyro samples not recorded"))
        upstream = model.stages[: model.stages.index(stage)]
        name = "gyroUnfilt"
    if any(s.enabled is not False for s in upstream):
        raise ValueError(i18n.text("Intermediate input not logged"))
    field = f"{name}[{axis}]"
    if (
        axis not in range(3)
        or session.get("fields", {}).get(field, {}).get("unit") != "deg/s"
    ):
        raise ValueError(i18n.text("Missing input or unknown unit"))
    return field


def replay(
    data, axis: int, first: int, stop: int, test: Trial, cancelled=lambda: False
) -> Replay:
    """Periodic PT response per block with a discarded guard before every Hann window."""
    a, b = test.reference, test.variant
    session = data.session
    if (
        not b.cutoff
        or not a.rate
        or trial(session, a.key, b.kind, b.cutoff, test.low, test.high) != test
    ):
        raise ValueError(i18n.text("Variant incompatible with the session"))
    name = inlet(session, a, axis)
    if not data.by_time or not 0 <= first < stop <= len(data.time):
        raise ValueError(i18n.text("Invalid selection or clock"))
    values = data.values[name]
    rate = a.rate
    stages = chain(session).stages
    downstream = tuple(
        s for s in stages[stages.index(a) + 1 :] if s.enabled is not False
    )
    derivative = all(s.modeled and s.rate == rate for s in downstream)
    if not derivative:
        downstream = ()

    # 32 pole decay times per cascade, plus one sample for differencing.
    def guard(stage):
        return ceil(32 / -log(pole(stage)))

    warm = max(guard(a), guard(b)) + sum(map(guard, downstream)) + 1
    hop = round(rate / 8)
    size = 2 * hop
    n = size + warm
    freq = np.fft.rfftfreq(size, 1 / rate)
    keep = (freq >= test.low) & (freq <= test.high)
    if not keep.any():
        raise ValueError(i18n.text("No replay lines in this band."))
    taper = np.hanning(size)
    weights = np.full(len(freq), 2.0)
    weights[[0, -1]] = 1
    weights = weights[keep] / (size * np.sum(taper**2))
    grid = np.arange(n)
    hz = grid[: n // 2 + 1] * (rate / n)
    hz[-1] = min(hz[-1], rate / 2)
    responses = (a.transfer(hz), b.transfer(hz))
    extra = np.ones_like(hz, dtype=complex)
    for stage in downstream:
        extra *= stage.transfer(hz)
    total = np.zeros((2, 2))
    count = 0

    def energy(x):
        x = x - x.mean(axis=1, keepdims=True)
        return np.sum(abs(np.fft.rfft(x * taper)[:, keep]) ** 2 * weights)

    for left, right in segments(session):
        starts = np.arange(
            max(first, left), min(stop, right) - n + 1, hop, dtype=np.int64
        )
        batch = max(1, min(32, 500000 // n))
        for pos in range(0, len(starts), batch):
            if cancelled():
                raise InterruptedError
            idx = starts[pos : pos + batch, None] + grid
            times = data.time[idx].astype(float)
            x = values[idx].astype(float)
            ok = np.isfinite(x).all(1) & (np.diff(times, axis=1) > 0).all(1)
            ok &= (
                np.max(
                    abs((times - times[:, :1]) * session["measured_hz"] / 1e6 - grid),
                    axis=1,
                )
                <= 0.5
            )
            if not ok.any():
                continue
            count += int(ok.sum())
            spectrum = np.fft.rfft(x[ok])
            for j, h in enumerate(responses):
                out = spectrum * h
                y = np.fft.irfft(out, n=n)
                total[0, j] += energy(y[:, warm:])
                if derivative:
                    end = np.fft.irfft(out * extra, n=n) if downstream else y
                    total[1, j] += energy(-rate * np.diff(end[:, warm - 1 :], axis=1))
    if not count:
        raise ValueError(i18n.text("No continuous and aligned window after warm-up"))
    total /= count
    return Replay(
        count,
        warm,
        (float(total[0, 0]), float(total[0, 1])),
        (float(total[1, 0]), float(total[1, 1])) if derivative else None,
    )
