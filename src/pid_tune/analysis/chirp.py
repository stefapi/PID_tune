"""Experimental reference from confirmed Betaflight CHIRP repetitions."""

import itertools
from dataclasses import dataclass

import numpy as np

from ..blackbox.settings import AXES
from .bode import Bode, bode
from .explorer import Traces
from .response import MIN_WINDOWS, RELATIVE_FLOOR, welch

# Source-reviewed insertion before rate error, with a separate RC feedforward path.
REVISIONS = {
    "Betaflight 2025.12.0-beta (9d3558c3f)",
    "Betaflight 2025.12.3-alpha (db7df6e48)",
}


@dataclass(frozen=True)
class Sweep:
    first: int
    stop: int
    start_us: int
    duration: float
    axis: str | None
    reason: str
    bounds: tuple[float, float] | None = None
    curve: Bode | None = None
    starts: np.ndarray | None = None
    power: np.ndarray | None = None
    size: int = 0
    rejected: int = 0
    method: str = "bf-chirp-h1-v1"


@dataclass(frozen=True)
class Reference:
    curve: Bode
    disagreement: np.ndarray


def combine(sweeps: list[Sweep]) -> Reference | None:
    """All selected repetitions must agree pairwise on their exact shared grid."""
    ordered = sorted(sweeps, key=lambda s: s.first)
    if (
        len(sweeps) < 2
        or len({s.axis for s in sweeps}) != 1
        or sweeps[0].axis not in AXES
        or any(x.stop > y.first for x, y in itertools.pairwise(ordered))
    ):
        return None
    curves = [s.curve for s in sweeps if s.curve is not None and not s.reason]
    if len(curves) != len(sweeps) or any(
        not np.array_equal(c.frequency, curves[0].frequency) for c in curves
    ):
        return None
    h = np.stack([c.transfer for c in curves])
    mean = h.mean(0)
    deviation = np.zeros(len(mean))
    for i, x in enumerate(h[:-1]):
        for y in h[i + 1 :]:
            norm = abs((x + y) / 2)
            deviation = np.maximum(
                deviation,
                np.divide(
                    abs(x - y), norm, out=np.full_like(norm, np.nan), where=norm > 1e-12
                ),
            )
    reason = np.select(
        [~np.isfinite(deviation), deviation > 0.15],
        ["intersection", "dispersion"],
        default="",
    )
    minimum = np.min([c.coherence for c in curves], axis=0)
    return Reference(bode(curves[0].frequency, mean, minimum, reason), deviation)


def candidates(session):
    known = session.get("chirp") or []
    pending = [
        {"start": s["start"], "end": s["end"], "axis": None}
        for s in session.get("flight_segments", [])
        if s.get("chirp_requested") and not s.get("chirp_confirmed")
    ]
    return sorted([*known, *pending], key=lambda q: q["start"])


def analyze(data, item, cancelled=lambda: False) -> Sweep:
    s = data.session
    a, b = item["start"], item["end"]
    axis = item["axis"]
    rate = s.get("measured_hz")
    bounds = None

    def result(reason, **kwargs):
        return Sweep(
            a,
            b,
            int(data.time[a]),
            float(data.time[b - 1] - data.time[a]) / 1e6,
            axis,
            reason,
            bounds,
            **kwargs,
        )

    revision = " ".join((s.get("firmware") or "").split()[:3])
    if s.get("family") != "2025.12.x" or revision not in REVISIONS:
        return result("firmware")
    if not s.get("chirp_debug_configured") or "debug[0]" not in data.values:
        return result("debug")
    if (
        not data.by_time
        or not s["capabilities"]["clock_valid"]
        or not rate
        or not 32 <= rate <= 100000
    ):
        return result("clock")
    if any(a < i["frame"] < b for i in s["interruptions"]):
        return result("break")
    segments = [q for q in s["flight_segments"] if q["start"] < b and q["end"] > a]
    if not segments or any(
        not q["armed"]
        or not q["chirp_requested"]
        or q["rx_or_failsafe_issue"]
        or q["mode"] != "acro"
        for q in segments
    ):
        return result("mode")
    p = data.values["debug[0]"][a:b].astype(float)
    if not np.isfinite(p).all() or np.any((p < 0) | (p > 31416)) or np.ptp(p) < 30000:
        return result("phase")
    active = np.flatnonzero(p)
    b = a + int(active[-1]) + 1
    a += int(active[0])

    def value(key):
        return s["parameters"].get(key, {}).get("value") or 0

    f0 = value("chirp_frequency_start_deci_hz") / 10
    f1 = value("chirp_frequency_end_deci_hz") / 10
    seconds = value("chirp_time_seconds")
    nominal = s.get("nominal_hz")
    if not nominal or not 0 < f0 < f1 < nominal / 2 or seconds <= 0:
        return result("settings")
    if abs(b - a - seconds * nominal) > max(3, 0.001 * seconds * nominal):
        return result("duration")
    phase = np.unwrap(data.values["debug[0]"][a:b].astype(float) / 5000)
    sweep = f0 * (f1 / f0) ** np.linspace(0, 1, len(phase))
    expected = seconds * (sweep - f0) / np.log(f1 / f0)
    if np.any(np.diff(phase) < -1e-3) or np.max(
        abs(phase / (2 * np.pi) - expected)
    ) > max(1.0, 0.002 * expected[-1]):
        return result("phase")
    sweep *= rate / nominal
    bounds = (float(sweep[0]), float(sweep[-1]))
    if axis not in AXES:
        return result("axis")
    index = AXES.index(axis)
    target = f"setpoint[{index}]"
    gyro = f"gyroADC[{index}]"
    if any(
        name not in data.values or data.channels[name].unit != "deg/s"
        for name in (target, gyro)
    ):
        return result("channels")
    x, y = (data.values[k][a:b].astype(float) for k in (target, gyro))
    if not np.isfinite(x).all() or not np.isfinite(y).all():
        return result("missing")
    # Require the inferred axis to follow the recorded phase, not just a stick movement.
    mid = (sweep >= 10) & (sweep <= 60)
    if mid.sum() < 32:
        return result("axis")
    centered = x[mid] - x[mid].mean()
    score = np.sqrt(2) * abs(np.mean(centered * np.exp(1j * phase[mid])))
    if score < 0.5 * max(1e-6, float(centered.std())):
        return result("axis")
    sp = welch(
        data.time[a:b].astype(np.int64),
        x,
        y,
        np.ones(len(x) - 1, bool),
        rate,
        a,
        cancelled,
    )
    if len(sp.starts) < MIN_WINDOWS:
        return result("few_windows", rejected=sp.rejected_clock)
    f = sp.frequency
    supported = np.zeros(len(f), bool)
    weights = []
    taper = np.hanning(sp.size)
    for start in sp.starts - a:
        if cancelled():
            raise InterruptedError
        end = start + sp.size
        supported |= (f >= sweep[start]) & (f <= sweep[end - 1])
        weights.append(abs(np.fft.rfft(x[start:end] * taper)) ** 2)
    power = sp.input_psd
    h = np.divide(sp.cross, power, out=np.full_like(sp.cross, np.nan), where=power > 0)
    reasons = np.select(
        [
            ~supported,
            power < max(1e-12, RELATIVE_FLOOR * power.max()),
            ~np.isfinite(sp.raw_coherence) | (sp.raw_coherence < 0.8),
        ],
        ["outside", "weak_input", "low_coherence"],
        default="",
    )
    curve = bode(f, h, sp.raw_coherence, reasons)
    return result(
        "" if curve.bands else "empty",
        curve=curve,
        starts=sp.starts,
        power=np.stack(weights),
        size=sp.size,
        rejected=sp.rejected_clock,
    )


def analyze_session(cache, session, cancelled=lambda: False):
    items = candidates(session)
    if not items:
        return ()
    names = [
        "debug[0]",
        *(f"{field}[{i}]" for i in range(3) for field in ("setpoint", "gyroADC")),
    ]
    data = Traces(cache / session["arrow"], session, names)
    results = []
    for item in items:
        if cancelled():
            raise InterruptedError
        results.append(analyze(data, item, cancelled))
    return tuple(results)
