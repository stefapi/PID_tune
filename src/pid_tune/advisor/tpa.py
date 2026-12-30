"""Exploratory high-throttle TPA evidence, independent of the raw D RMS table."""

from math import isfinite

import numpy as np

from ..analysis.timeline import intervals
from ..blackbox.settings import AXES
from .observations import link

GAS = "setpoint[3]"
COMMANDS = tuple(f"setpoint[{i}]" for i in range(3))
MARGIN = "motorMargin"


def passages(data, gas, threshold, low, rate, cancelled):
    """Retain one stable 128 ms window per excursion, before inspecting responses."""
    size = round(rate * 0.128)
    dt = 1e6 / rate
    margin = data.values[MARGIN]
    commands = [data.values[k] for k in COMMANDS]
    below, above = [], []
    for left, right in data.session["free_flight_ranges"]:
        local = gas[left:right]
        for mask, group in (
            ((local >= max(15, low + 2)) & (local <= threshold - 2), below),
            ((local >= threshold + 15) & (local <= 100), above),
        ):
            for start, stop in intervals(mask):
                if cancelled():
                    raise InterruptedError
                for a in range(left + start, left + stop - size + 1, size // 2):
                    w = slice(a, a + size)
                    ticks = np.diff(data.time[w].astype(float))
                    if (
                        not np.all((ticks >= 0.75 * dt) & (ticks <= 1.25 * dt))
                        or not np.all((margin[w] >= 5) & (margin[w] <= 100))
                        or np.ptp(gas[w]) > 10
                        or any(
                            not np.all(np.abs(x[w]) <= 100) or np.ptp(x[w]) > 30
                            for x in commands
                        )
                    ):
                        continue
                    group.append(
                        (
                            w,
                            np.array([x[w].mean() for x in commands]),
                            float(gas[w].mean()),
                        )
                    )
                    break
    # Match without replacement. Never pick controls based on spectral content.
    pairs = []
    if not below:
        return pairs
    controls = np.stack([ref[1] for ref in below])
    for high in above:
        if cancelled():
            raise InterruptedError
        distances = np.max(np.abs(controls - high[1]), axis=1)
        i = int(np.argmin(distances))
        if distances[i] <= 20:
            pairs.append((below[i], high))
            controls[i] = np.inf
    return pairs


def spectrum(values, taper, band):
    centered = values - values.mean(axis=1, keepdims=True)
    power = abs(np.fft.rfft(centered * taper, axis=1)[:, band]) ** 2
    return power * (2 / (len(taper) * np.dot(taper, taper)))


def contrast(data, axis, pairs, rate, cancelled):
    i = AXES.index(axis)
    d, gyro = f"axisD[{i}]", f"gyroADC[{i}]"
    if not all(
        k in data.values and data.session["fields"].get(k, {}).get("unit") == unit
        for k, unit in ((d, "raw"), (gyro, "deg/s"))
    ):
        return None
    size = round(rate * 0.128)
    taper = np.hanning(size)
    hz = np.fft.rfftfreq(size, 1 / rate)
    band = (hz >= 80) & (hz <= 250)
    observed = []
    for ref, high in pairs:
        if cancelled():
            raise InterruptedError
        blocks = [
            np.array([data.values[k][item[0]] for k in (d, gyro)], dtype=float)
            for item in (ref, high)
        ]
        if not np.isfinite(blocks).all():
            continue
        base, active = (spectrum(block, taper, band) for block in blocks)
        # A broadband rise alone is insufficient. Require a common narrow peak.
        peaks = active.argmax(axis=1)
        power = active.sum(axis=1)
        hit = (
            abs(int(peaks[0]) - int(peaks[1])) <= 1
            and np.all(active.max(axis=1) >= 0.25 * power)
            and np.all(power >= 4 * base.sum(axis=1))
            and power[0] >= 1
            and power[1] >= 1
        )
        observed.append(
            (bool(hit), ref, high, float(hz[band][peaks[1]]), base.sum(axis=1), power)
        )
    hits = [item for item in observed if item[0]]
    out = {"pairs": len(pairs), "valid": len(observed), "support": len(hits)}
    if hits:
        center = float(np.median([item[2][2] for item in hits]))
        _, ref, high, peak, base_power, high_power = min(
            hits, key=lambda item: abs(item[2][2] - center)
        )

        def proof(item):
            w = item[0]
            return link(
                data,
                axis,
                w.start,
                w.stop,
                w.start,
                [GAS, COMMANDS[i], gyro, d, MARGIN],
            )

        out.update(
            gas_percent=high[2],
            reference_gas_percent=ref[2],
            frequency_hz=peak,
            d_rms=np.sqrt([base_power[0], high_power[0]]).tolist(),
            gyro_rms_dps=np.sqrt([base_power[1], high_power[1]]).tolist(),
            below=proof(ref),
            above=proof(high),
        )
    return out


def measure(data, gas, rows, values, cancelled):
    rate = data.session.get("measured_hz")
    low = values["tpa_low_breakpoint"]
    candidates = [r for r in rows if r["family"] == "tpa" and r["reason"] == "inspect"]
    if (
        not candidates
        or gas is None
        or not rate
        or not isfinite(rate)
        or not 640 <= rate <= 32000
        or not low
        or not 1000 <= low <= values["tpa_breakpoint"]
        or MARGIN not in data.values
        or not all(
            k in data.values
            and data.session["fields"].get(k, {}).get("unit") == "deg/s"
            for k in COMMANDS
        )
    ):
        return
    pairs = passages(
        data,
        gas,
        candidates[0]["threshold_percent"],
        (low - 1000) / 10,
        rate,
        cancelled,
    )
    for row in candidates:
        if evidence := contrast(data, row["axis"], pairs, rate, cancelled):
            row["contrast"] = evidence
