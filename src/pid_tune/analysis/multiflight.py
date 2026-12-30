"""Common-support comparisons of independent Acro selections, without clock alignment."""

from dataclasses import dataclass

import numpy as np

from pid_tune import i18n

from .bode import free_bode
from .confrontation import sample
from .explorer import Traces
from .noise import spectra
from .response import Response, reconstruct, welch
from .tracking import Metrics, PeakTrace, measure_tracking, peak_trace

PROFILE = "acro-multiflight-v1"


@dataclass(frozen=True)
class Selection:
    session: dict
    start_us: int
    stop_us: int

    @property
    def key(self):
        return self.session["sha256"], self.session["offset"]


@dataclass(frozen=True)
class Windows:
    rate: float
    size: int
    starts: np.ndarray
    classes: np.ndarray
    density: dict[int, np.ndarray]
    rejected: int
    method: str


@dataclass(frozen=True)
class Measurement:
    metrics: Metrics
    trace: PeakTrace
    response: Response
    windows: int
    class_counts: tuple[int, ...]
    excluded: int
    density: np.ndarray
    band_rms: float
    band_db: float | None


@dataclass(frozen=True)
class Comparison:
    gas: tuple[int, ...]
    edges: np.ndarray
    frequency: np.ndarray
    transfer: np.ndarray
    results: tuple[Measurement, ...]
    method: str = PROFILE


def windows(data, selection, axis, cancelled):
    s = selection.session
    rate = s.get("measured_hz")
    if not data.by_time or not s["capabilities"]["clock_valid"] or not rate:
        raise ValueError(i18n.text("Clock or sample rate unavailable"))
    gyro = f"gyroADC[{axis}]"
    target = f"setpoint[{axis}]"
    gas = "setpoint[3]"
    for k, u in ((gyro, "deg/s"), (target, "deg/s"), (gas, "%")):
        if k not in data.channels or data.channels[k].unit != u:
            raise ValueError(
                i18n.text("{0} absent or incompatible unit").format(f"{k}")
            )
    if not s["capabilities"]["mixer_throttle"]:
        raise ValueError(i18n.text("Mixer throttle unavailable", context="multiflight"))
    if (
        not 0
        <= selection.start_us
        < selection.stop_us
        <= int(data.time[-1]) - int(data.time[0]) + 1
    ):
        raise ValueError(i18n.text("Invalid time range"))
    first, stop = data.interval(
        int(data.time[0]) + selection.start_us, int(data.time[0]) + selection.stop_us
    )
    ranges = []
    for a, b in s["free_flight_ranges"]:
        cuts = data.cuts[(data.cuts > a) & (data.cuts < b)]
        ranges.extend(zip([a, *cuts], [*cuts, b], strict=True))
    if not ranges:
        raise ValueError(i18n.text("No free Acro range", context="multiflight"))
    n = spectra(data.time, data.values[gyro], rate, ranges, first, stop, cancelled)
    g = data.values[gas]
    valid = np.isfinite(g) & (g >= 0) & (g <= 100) & np.isfinite(data.values[target])
    missing = np.r_[0, np.cumsum(~valid)]
    ok = missing[n.starts + n.size] == missing[n.starts]
    starts = n.starts[ok]
    if not len(starts):
        raise ValueError(
            i18n.text("No continuous 250 ms window with throttle, gyro and setpoint")
        )
    sums = np.r_[0.0, np.cumsum(np.where(valid, g, 0.0), dtype=float)]
    means = (sums[starts + n.size] - sums[starts]) / n.size
    classes = np.clip(means // 10, 0, 9).astype(int)
    density = {}
    for k in np.unique(classes):
        if cancelled():
            raise InterruptedError
        density[int(k)] = n.psd[np.flatnonzero(ok)[classes == k]].mean(axis=0)
    return Windows(
        rate,
        n.size,
        starts,
        classes,
        density,
        n.rejected_clock + n.rejected_missing + int((~ok).sum()),
        n.method,
    )


def rebin(density, spacing, edges):
    """Integrate native bin cells over identical physical bands, in linear power."""
    boundaries = (np.arange(len(density) + 1) - 0.5) * spacing
    cumulative = np.r_[0.0, np.cumsum(density) * spacing]
    return np.diff(np.interp(edges, boundaries, cumulative)) / np.diff(edges)


def measure(data, axis, w, gas, edges, cancelled):
    starts = w.starts[np.isin(w.classes, gas)]
    first = int(starts[0])
    stop = int(starts[-1]) + w.size
    # Union of interior sample pairs. Touching windows never bridge a cut.
    count = np.zeros(stop - first, dtype=np.int32)
    count[starts - first] += 1
    count[starts - first + w.size - 1] -= 1
    pairs = np.cumsum(count[:-1]) > 0
    t = data.time[first:stop].astype(np.int64)
    x = data.values[f"setpoint[{axis}]"][first:stop].astype(float)
    y = data.values[f"gyroADC[{axis}]"][first:stop].astype(float)
    metrics = measure_tracking(t, x - y, pairs, first)
    response = reconstruct(welch(t, x, y, pairs, w.rate, first, cancelled))
    native = np.mean([w.density[k] for k in gas], axis=0)
    psd = rebin(native, w.rate / w.size, edges)
    power = float(psd @ np.diff(edges))
    return Measurement(
        metrics,
        peak_trace(t, x, y, pairs, first, metrics),
        response,
        len(starts),
        tuple(int(np.count_nonzero(w.classes == k)) for k in gas),
        w.rejected + len(w.starts) - len(starts),
        psd,
        float(np.sqrt(power)),
        float(10 * np.log10(power)) if power > 0 else None,
    )


def common_grid(windows_by_flight, low, high):
    if len({w.method for w in windows_by_flight}) != 1:
        raise ValueError(i18n.text("Incompatible spectral methods"))
    gas = tuple(sorted(set.intersection(*(set(w.density) for w in windows_by_flight))))
    if not gas:
        raise ValueError(i18n.text("No throttle class common to selections"))
    spacing = max(w.rate / w.size for w in windows_by_flight)
    high = min(high, min(w.rate / 2 for w in windows_by_flight))
    if not 0 < low < high or high - low < spacing:
        raise ValueError(i18n.text("Inadequate communal band under Nyquist"))
    return gas, np.linspace(low, high, 1 + int((high - low) / spacing))


def common_response(results):
    if len({r.response.method for r in results}) != 1:
        raise ValueError(i18n.text("Incompatible response methods"))
    spectra = [r.response.spectrum for r in results]
    coarse = max(spectra, key=lambda s: s.frequency[1])
    limit = min(100.0, *(s.frequency[-1] for s in spectra))
    grid = coarse.frequency[(coarse.frequency >= 5) & (coarse.frequency <= limit)]
    h = np.array([sample(free_bode(s), grid)[0] for s in spectra])
    h[:, ~np.all(np.isfinite(h), axis=0)] = np.nan
    return grid, h


def compare(cache, selections, axis, low=20.0, high=500.0, cancelled=lambda: False):
    if not 2 <= len(selections) <= 4 or len({s.key for s in selections}) != len(
        selections
    ):
        raise ValueError(i18n.text("Select two to four separate sessions"))
    if axis not in (0, 1, 2):
        raise ValueError(i18n.text("Invalid axis"))

    def run(selection, fn, *args):
        if cancelled():
            raise InterruptedError
        s = selection.session
        try:
            data = Traces(
                cache / s["arrow"],
                s,
                [f"gyroADC[{axis}]", f"setpoint[{axis}]", "setpoint[3]"],
            )
            return fn(data, *args, cancelled)
        except (ValueError, KeyError, OSError) as exc:
            raise ValueError(f"{s['file']} · session {s['index']} · {exc}") from exc

    groups = [run(s, windows, s, axis) for s in selections]
    gas, edges = common_grid(groups, low, high)
    results = tuple(
        run(s, measure, axis, w, gas, edges)
        for s, w in zip(selections, groups, strict=True)
    )
    grid, h = common_response(results)
    return Comparison(gas, edges, grid, h, results)


def delta(reference, value, relative=True):
    if reference is None or value is None:
        return None, None
    d = value - reference
    return d, 100 * d / reference if relative and reference else None
