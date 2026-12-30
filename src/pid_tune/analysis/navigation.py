"""Versioned references to native samples. No cache paths or display pixels."""

import json
from dataclasses import dataclass

import numpy as np

from pid_tune import i18n

from .explorer import HELD, Traces


@dataclass(frozen=True)
class Selection:
    start: int
    end: int
    pins: tuple[int, ...]
    axis: int
    view: str
    signals: tuple[str, ...]

    def encode(self, data: Traces) -> str:
        s = data.session
        first, stop = data.interval(self.start, self.end)
        return json.dumps(
            {
                "version": 1,
                "file": s["file"],
                "sha256": s["sha256"],
                "session": s["index"],
                "offset": s["offset"],
                "frames": len(data.x),
                "unit": "us" if data.by_time else "frame",
                "start": self.start,
                "end": self.end,
                "pins": self.pins,
                "anchors": [
                    [i, int(data.time[i])] for i in (first, stop - 1, *self.pins)
                ],
                "axis": self.axis,
                "view": self.view,
                "signals": self.signals,
            },
            ensure_ascii=False,
        )

    @classmethod
    def decode(cls, text: str, data: Traces) -> Selection:
        try:
            if len(text) > 65536:
                raise ValueError
            obj = json.loads(text)
            if not isinstance(obj, dict) or obj.get("version") != 1:
                raise ValueError
            start, end, axis = obj["start"], obj["end"], obj["axis"]
            pins, names = obj["pins"], obj["signals"]
            if not (
                isinstance(pins, list)
                and len(pins) <= 2
                and all(type(n) is int for n in (start, end, axis, *pins))
                and 0 <= axis <= 2
                and all(0 <= i < len(data.x) for i in pins)
                and int(data.x[0]) <= start < end <= int(data.x[-1]) + 1
                and isinstance(names, list)
                and 1 <= len(names) <= 8
                and all(isinstance(k, str) and k and k != "time" for k in names)
                and len(set(names)) == len(names)
                and isinstance(obj["view"], str)
            ):
                raise ValueError
            first, stop = data.interval(start, end)
            if first == stop:
                raise ValueError
            result = cls(start, end, tuple(pins), axis, obj["view"], tuple(names))
            # The file may have moved or been renamed. Its contents and sample
            # anchors must still match, including on non-monotonic clocks.
            expected = json.loads(result.encode(data))
            for key in ("sha256", "offset", "frames", "unit", "anchors", "session"):
                if obj[key] != expected[key]:
                    raise ValueError
            return result
        except (ValueError, TypeError, KeyError, RecursionError) as exc:
            raise ValueError(
                i18n.text("Reference invalid or incompatible with this session.")
            ) from exc


def missing_ranges(data: Traces, name: str, start: int, end: int) -> np.ndarray:
    """Return absent native values as half-open frame ranges, independent of clock gaps."""
    a, b = data.interval(start, end)
    missing = ~np.isfinite(data.values[name][a:b])
    return (
        np.flatnonzero(np.diff(missing, prepend=False, append=False)).reshape(-1, 2) + a
    )


def channel_hz(data: Traces, name: str, start: int, end: int) -> float | None:
    """Mean cadence over adjacent valid samples, excluding interruptions."""
    a, b = data.interval(start, end)
    if not data.by_time or b - a < 2 or name in HELD:
        return None
    valid = np.isfinite(data.values[name][a:b])
    pairs = valid[:-1] & valid[1:]
    cuts = data.cuts[
        data.cuts.searchsorted(a, side="right") : data.cuts.searchsorted(b)
    ]
    pairs[cuts - a - 1] = False
    elapsed = np.sum(np.diff(data.time[a:b]), where=pairs, dtype=np.float64)
    return float(1e6 * np.count_nonzero(pairs) / elapsed) if elapsed else None
