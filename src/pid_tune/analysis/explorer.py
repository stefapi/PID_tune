"""Native samples for interactive display, hit testing and lossless CSV selection."""

import csv
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

from ..storage.arrow import projected_batches

HELD = {
    "flightModeFlags",
    "stateFlags",
    "failsafePhase",
    "rxSignalReceived",
    "rxFlightChannelsValid",
}


@dataclass(frozen=True)
class Channel:
    unit: str
    sources: tuple[str, ...]
    operation: str = "native"
    origin: float = 0
    factor: float = 1

    def evaluate(self, data: dict[str, np.ndarray], cuts: np.ndarray) -> np.ndarray:
        first = data[self.sources[0]]
        if self.operation == "native":
            return first
        if self.operation == "linear":
            return (first - self.origin) * self.factor
        if self.operation == "difference":
            return first - data[self.sources[1]]
        if self.operation == "sum":
            return sum((data[k] for k in self.sources[1:]), start=first)
        if self.operation == "product":
            return first.astype(float) * data[self.sources[1]]
        if self.operation == "acceleration":
            dt = np.diff(data["time"].astype(float))
            result = np.full(first.shape, np.nan)
            np.divide(
                np.diff(first.astype(float)) * 1e6, dt, where=dt > 0, out=result[1:]
            )
            result[cuts] = np.nan
            return result
        if self.operation == "weight":
            magnitude = np.abs(first.astype(float))
            total = magnitude.copy()
            for k in self.sources[1:]:
                total += np.abs(data[k].astype(float))
            return np.divide(
                100 * magnitude, total, where=total > 0, out=np.full_like(total, np.nan)
            )
        if self.operation in ("minimum", "maximum", "margin"):
            result = first.astype(float)
            if self.operation == "margin":
                result = 50 - np.abs((result - self.origin) * self.factor - 50)
            for k in self.sources[1:]:
                if self.operation == "margin":
                    np.minimum(
                        result,
                        50 - np.abs((data[k] - self.origin) * self.factor - 50),
                        out=result,
                    )
                else:
                    op = np.minimum if self.operation == "minimum" else np.maximum
                    op(result, data[k], out=result)
            return result
        raise ValueError(self.operation)


def catalogue(session: dict) -> dict[str, Channel]:
    signals = {
        name: Channel(meta["unit"], (name,)) for name, meta in session["fields"].items()
    }
    for name, c in session["capabilities"]["conversions"].items():
        signals.setdefault(
            name, Channel(c["unit"], (c["source"],), "linear", c["origin"], c["factor"])
        )
    clock = session["capabilities"].get("clock_valid", False)
    electrical = ("vbatLatest", "amperageLatest")
    if clock and all(
        k in signals and signals[k].unit == u
        for k, u in zip(electrical, ("V", "A"), strict=True)
    ):
        signals.setdefault("power", Channel("W", electrical, "product"))
    motors = tuple(
        sorted(
            (k for k in signals if re.fullmatch(r"motor\[\d+\]", k)),
            key=lambda k: int(k[6:-1]),
        )
    )
    if motors:
        unit = signals[motors[0]].unit
        signals.setdefault("motorMin", Channel(unit, motors, "minimum"))
        signals.setdefault("motorMax", Channel(unit, motors, "maximum"))
        for a, b in combinations(motors, 2):
            signals.setdefault(
                f"motorDelta[{a[6:-1]},{b[6:-1]}]", Channel(unit, (a, b), "difference")
            )
        scales = [signals.get("motorPercent" + k[5:]) for k in motors]
        scale = scales[0]
        if scale and all(
            c
            and c.operation == "linear"
            and (c.origin, c.factor) == (scale.origin, scale.factor)
            for c in scales
        ):
            signals.setdefault(
                "motorMargin",
                Channel("%", motors, "margin", scale.origin, scale.factor),
            )
    for i in range(3):
        pair = (f"setpoint[{i}]", f"gyroADC[{i}]")
        if all(k in signals and signals[k].unit == "deg/s" for k in pair):
            signals.setdefault(f"error[{i}]", Channel("deg/s", pair, "difference"))
        if clock and pair[1] in signals and signals[pair[1]].unit == "deg/s":
            signals.setdefault(
                f"acceleration[{i}]",
                Channel("deg/s²", (pair[1], "time"), "acceleration"),
            )
        terms = tuple(f"axis{t}[{i}]" for t in "PIDF" if f"axis{t}[{i}]" in signals)
        if terms:
            name = "sum" + "".join(t[4] for t in terms) + f"[{i}]"
            signals.setdefault(name, Channel("raw", terms, "sum"))
            for term in terms:
                sources = (term, *(k for k in terms if k != term))
                signals.setdefault(
                    f"weight{term[4]}[{i}]", Channel("%", sources, "weight")
                )
    return signals


def _safe_header(name: str) -> str:
    return (
        "'" + name
        if name.lstrip().startswith(("=", "+", "-", "@"))
        or name.startswith(("\r", "\n", "\t"))
        else name
    )


def sensitive(name: str) -> bool:
    return bool(
        re.search(
            r"gps|latitude|longitude|coord|device|serial|uid|identifier|craft|pilot|home|location|^(lat|lon|id)(?:$|\[|_)",
            name,
            re.IGNORECASE,
        )
    )


class Traces:
    """Load only the projected source columns of the current view."""

    def __init__(self, path: Path, session: dict, names: list[str]):
        self.session = session
        catalog = catalogue(session)
        self.channels = {k: catalog[k] for k in names if k in catalog and k != "time"}
        wanted = {"time", *(s for c in self.channels.values() for s in c.sources)}
        columns: dict[str, list[np.ndarray]] = {k: [] for k in wanted}
        with projected_batches(path, list(wanted)) as (_, batches):
            for batch in batches():
                for k, arrays in columns.items():
                    arrays.append(batch.column(k).to_numpy(zero_copy_only=False))
        data = {k: np.concatenate(arrays) for k, arrays in columns.items()}
        self.time = data["time"]
        if len(self.time) != session["frames"]:
            raise ValueError("Nombre de trames incohérent dans le cache")
        self.by_time = bool(np.all(self.time[1:] > self.time[:-1]))
        self.x = self.time if self.by_time else np.arange(len(self.time))
        self.cuts = np.array([i["frame"] for i in session["interruptions"]], dtype=int)
        self.values = {
            name: c.evaluate(data, self.cuts) for name, c in self.channels.items()
        }

    def interval(self, start: int, end: int) -> tuple[int, int]:
        """Half-open bounds in microseconds (frame numbers on invalid clocks)."""
        a, b = np.searchsorted(self.x, [start, end])
        return int(a), int(b)

    def closest(self, position: float) -> int:
        i = int(self.x.searchsorted(position))
        if i and (i == len(self.x) or position - self.x[i - 1] <= self.x[i] - position):
            i -= 1
        return i

    def paths(
        self, name: str, start: int, end: int, width: int
    ) -> Iterator[np.ndarray]:
        """Keep first/last and ordered extrema per pixel, splitting gaps and nulls."""
        a, b = self.interval(start, end)
        if b <= a or width <= 0:
            return
        y = self.values[name]
        valid = np.isfinite(y[a:b])
        edges = np.flatnonzero(np.diff(valid.astype(np.int8), prepend=0, append=0)) + a
        for left, right in edges.reshape(-1, 2):
            cuts = self.cuts[
                self.cuts.searchsorted(left, side="right") : self.cuts.searchsorted(
                    right
                )
            ]
            for stop in [*cuts, right]:
                if stop - left <= width * 2:
                    yield np.arange(left, stop)
                else:
                    pixels = (self.x[left:stop] - start) * width // (end - start)
                    bounds = np.r_[0, np.flatnonzero(np.diff(pixels)) + 1, stop - left]
                    values = y[left:stop]
                    extrema = []
                    for op in (np.minimum, np.maximum):
                        levels = op.reduceat(values, bounds[:-1])
                        hits = np.flatnonzero(
                            values == np.repeat(levels, np.diff(bounds))
                        )
                        extrema.append(hits[np.searchsorted(hits, bounds[:-1])])
                    yield left + np.unique(np.r_[0, *extrema, stop - left - 1])
                left = stop

    def export(
        self,
        target: Path,
        start: int,
        end: int,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> int:
        """Write native samples atomically. An interrupted export preserves the old file."""
        if target.suffix.lower() != ".csv":
            raise ValueError("Choisissez un fichier .csv")
        a, b = self.interval(start, end)
        if b <= a:
            raise ValueError("La sélection ne contient aucune trame")
        names = [k for k in self.channels if not sensitive(k)]
        if not names:
            raise ValueError("Aucun signal exportable dans cette sélection")
        headers = ["time [us]", "relative_time [us]"]
        for name in names:
            held = " held" if name in HELD else ""
            headers.append(_safe_header(f"{name} [{self.channels[name].unit}]{held}"))
        with NamedTemporaryFile(
            mode="w", dir=target.parent, encoding="utf-8", newline="", delete=False
        ) as out:
            temp = Path(out.name)
            try:
                writer = csv.writer(out)
                writer.writerow(headers)
                for pos in range(a, b, 4096):
                    if cancelled():
                        raise InterruptedError("Export annulé")
                    block = slice(pos, min(pos + 4096, b))
                    t = self.time[block]
                    columns = [t.tolist(), (t - self.time[0]).tolist()]
                    for k in names:
                        values = self.values[k][block]
                        cells = values.tolist()
                        for i in np.flatnonzero(~np.isfinite(values)):
                            cells[i] = None
                        columns.append(cells)
                    writer.writerows(zip(*columns, strict=True))
                out.close()
                if cancelled():
                    raise InterruptedError("Export annulé")
                temp.replace(target)
            finally:
                out.close()
                temp.unlink(missing_ok=True)
        return b - a
