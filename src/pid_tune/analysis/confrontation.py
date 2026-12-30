"""Descriptive comparison within one verified flight. No feedforward correction."""

from dataclasses import dataclass

import numpy as np

from pid_tune import i18n

from .bode import Bode, free_bode
from .explorer import Traces
from .navigation import Selection
from .response import window_spectrum
from .tracking import tracking


@dataclass(frozen=True)
class Conditions:
    throttle: float | None
    rpm: float | None
    battery_raw: float | None
    f_peak: float | None


@dataclass(frozen=True)
class Free:
    curve: Bode
    windows: int
    conditions: Conditions
    weight: int | None


@dataclass(frozen=True)
class Comparison:
    frequency: np.ndarray
    reference: np.ndarray
    free: np.ndarray
    reference_reason: np.ndarray
    free_reason: np.ndarray
    common: np.ndarray
    delta: np.ndarray
    median_pct: float | None
    blocker: str
    method: str = "acro-chirp-v1"


def sample(curve, grid):
    """Use only adjacent qualified complex samples. Never bridge a hole."""
    f = curve.frequency
    right = np.searchsorted(f, grid).clip(0, len(f) - 1)
    left = np.where(f[right] == grid, right, right - 1).clip(0)
    inside = (grid >= f[0]) & (grid <= f[-1])
    reason = np.where(
        curve.reasons[left] != "", curve.reasons[left], curve.reasons[right]
    )
    reason = np.where(inside, reason, "outside")
    return np.where(reason == "", np.interp(grid, f, curve.transfer), np.nan), reason


def compare(reference: Bode, free: Free, passages: list[Conditions]) -> Comparison:
    """5–100 Hz on the coarser native grid. A shared bin need not be comparable."""
    coarse = max((reference, free.curve), key=lambda c: c.frequency[1])
    grid = coarse.frequency[(coarse.frequency >= 5) & (coarse.frequency <= 100)]
    h, r = sample(reference, grid)
    g, s = sample(free.curve, grid)
    r[(r == "") & (abs(h) < 1e-6)] = "null"
    common = (r == "") & (s == "") & np.isfinite(g) & np.isfinite(h)
    peaks = [v.f_peak for v in [free.conditions, *passages]]
    blocker = ""
    if len(passages) < 2:
        blocker = "repetitions"
    elif free.weight or any(peaks):
        blocker = "feedforward"
    elif free.weight is None or None in peaks:
        blocker = "unknown_f"
    elif not common.any():
        blocker = "disjoint"
    delta = np.full(len(grid), complex(np.nan, np.nan))
    median = None
    if not blocker:
        delta[common] = g[common] / h[common] - 1
        median = float(100 * np.median(abs(delta[common])))
    return Comparison(grid, h, g, r, s, common, delta, median, blocker)


def conditions(data, axis, starts, size):
    mask = np.zeros(len(data.time), bool)
    for start in starts:
        mask[start : start + size] = True

    def values(k):
        a = data.values.get(k)
        if a is None or not mask.any():
            return None
        v = a[mask]
        return v if np.isfinite(v).all() else None

    def mean(k):
        a = values(k)
        return float(a.mean()) if a is not None else None

    motors = [mean(k) for k in data.values if k.startswith("motorHz[")]
    rpm = (
        float(60 * np.mean(motors))
        if motors and all(v is not None and v > 0 for v in motors)
        else None
    )
    f = values(f"axisF[{axis}]")
    return Conditions(
        mean("setpoint[3]"),
        rpm,
        mean("vbatLatest"),
        float(abs(f).max()) if f is not None else None,
    )


def moderate(data, i, s, cancelled):
    gas = data.values.get("setpoint[3]")
    names = [f"setpoint[{j}]" for j in range(3)]
    if gas is None or any(k not in data.values for k in names):
        return None
    starts = []
    for a in s.starts:
        if cancelled():
            raise InterruptedError
        sl = slice(a, a + s.size)
        if (
            gas[sl].min() > 12
            and gas[sl].max() < 45
            and all(abs(data.values[k][sl]).max() < 400 for k in names)
            and data.values[names[i]][sl].std() > 6
        ):
            starts.append(a)
    return window_spectrum(
        data.values[names[i]],
        data.values[f"gyroADC[{i}]"],
        np.asarray(starts, dtype=np.int64),
        s.size,
        s.rate,
        0,
        s.rejected_clock,
        cancelled,
    )


def prepare(cache, session, sweeps, analysis=None, cancelled=lambda: False):
    """Use the frozen tracking selection or the complete session by default."""
    names = [
        "setpoint[3]",
        "vbatLatest",
        *(f"motorHz[{i}]" for i in range(8)),
        *(
            f"{name}[{i}]"
            for i in range(3)
            for name in ("setpoint", "gyroADC", "axisF")
        ),
    ]
    data = Traces(cache / session["arrow"], session, names)
    if analysis is None:
        ref = Selection(
            int(data.x[0]),
            int(data.x[-1]) + 1,
            (),
            0,
            i18n.text("PID tracking"),
            ("gyroADC[0]",),
        ).encode(data)
        analysis = tracking(cache, session, ref, cancelled=cancelled)
    else:
        Selection.decode(analysis.reference, data)
    result = {}
    contexts = {}
    ff = session["parameters"].get("ff_weight", {}).get("value") or {}
    for i, axis in enumerate(analysis.axes):
        if not axis.response:
            continue
        spec = axis.response.spectrum
        for q in sweeps:
            if q.axis == axis.axis and not q.reason:
                contexts[q.first] = conditions(data, i, q.starts, q.size)
        for key, s in (("all", spec), ("moderate", moderate(data, i, spec, cancelled))):
            if s is not None:
                result[axis.axis, key] = Free(
                    free_bode(s),
                    len(s.starts),
                    conditions(data, i, s.starts, s.size),
                    ff.get(axis.axis),
                )
    return result, contexts
