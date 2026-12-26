"""Fixed-time command profiles and optional pre-maneuver context."""

from dataclasses import dataclass

import numpy as np

from ..blackbox.settings import AXES
from .capabilities import pole_pairs

GRID_US = np.arange(-150000, 1000, 1000)


@dataclass(frozen=True)
class Inputs:
    # Rows are the primary axis, remaining axes in AXES order, then throttle.
    series: tuple[tuple[float, ...], ...] = ()
    missing: tuple[str, ...] = ()
    motor_hz: float | None = None
    cell_v: float | None = None


def optional_channels(session):
    fields = session.get("fields", {})
    params = session.get("parameters", {})
    names = []
    if params.get("dshot_bidir", {}).get("value") == 1:
        for name, spec in session["capabilities"].get("conversions", {}).items():
            if (
                name.startswith("motorHz[")
                and spec["unit"] == "Hz"
                and fields.get(spec["source"], {}).get("unit") == "raw_eRPM"
            ):
                names.append(name)
    # Do not compare a subset of a motor bank against a full one.
    expected = {k[k.index("[") :] for k in fields if k.startswith(("motor[", "eRPM["))}
    if expected != {name[name.index("[") :] for name in names}:
        names.clear()
    cells = session.get("cell_count")
    if (
        type(cells) is int
        and cells > 0
        and fields.get("vbatLatest", {}).get("unit") == "V"
    ):
        names.append("vbatLatest")
    return names


def context(session, data, start, event, optional):
    # Strictly before the command grid. Never include a response after t0.
    times = data.time[start : event.anchor].astype(np.int64, copy=False) - event.at_us
    if not optional or not len(times) or times[0] > -250000:
        return None, None
    a, b = times.searchsorted([-250000, -150000])
    if b - a < 2:
        return None, None
    sl = slice(start + a, start + b)
    cell = None
    if "vbatLatest" in optional:
        v = data.values["vbatLatest"][sl]
        if np.all(np.isfinite(v) & (v > 0)):
            cell = float(v.mean() / session["cell_count"])
    motors = [name for name in optional if name.startswith("motorHz[")]
    if not motors:
        return None, cell
    poles = session.get("rpm_poles") or session["parameters"]["motor_poles"]["value"]
    limit = 1200000 / (60 * pole_pairs(poles))
    hz = np.stack([data.values[name][sl] for name in motors])
    if not np.all((hz > 0) & (hz <= limit)):
        return None, cell
    return float(hz.mean()), cell


def extract(session, data, event, commands, gas, optional):
    motor, cell = context(session, data, event.view[0], event, optional)
    start = event.view[0]
    times = (
        data.time[start : event.anchor + 1].astype(np.int64, copy=False) - event.at_us
    )
    if times[0] > GRID_US[0]:
        return Inputs(missing=("short",), motor_hz=motor, cell_v=cell)
    left = int(times.searchsorted(GRID_US[0], side="right")) - 1
    times = times[left:]
    sl = slice(start + left, event.anchor + 1)
    signals = [(event.axis, commands[event.axis])]
    signals.extend((a, commands.get(a)) for a in AXES if a != event.axis)
    signals.append(("gas", gas))
    series = []
    missing = []
    for key, signal in signals:
        if signal is None or not np.isfinite(signal[sl]).all():
            missing.append("unknown_gas" if key == "gas" else "missing_" + key)
            continue
        y = np.interp(GRID_US, times, signal[sl])
        if key == event.axis:
            y *= event.direction
        series.append(tuple(y.tolist()))
    return Inputs(tuple(series) if not missing else (), tuple(missing), motor, cell)
