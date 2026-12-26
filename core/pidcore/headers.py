"""Blackbox session boundaries and conservative, firmware-aware metadata."""

import mmap
import re
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

SIGNATURE = b"H Product:Blackbox flight data recorder by Nicholas Sherlock"


@dataclass(frozen=True)
class Session:
    offset: int
    end: int
    headers: dict[str, str]
    data_start: int

    @property
    def names(self) -> list[str]:
        return [
            s.strip()
            for key in ("Field I name", "Field S name")
            for s in self.headers.get(key, "").split(",")
            if s.strip()
        ]

    @property
    def family(self) -> str:
        revision = self.headers.get("Firmware revision", "")
        for prefix in ("3.1.", "2025.12."):
            if revision.startswith("Betaflight " + prefix):
                return prefix + "x"
        return "unknown"


def sessions(path: Path) -> Iterator[Session]:
    if not path.stat().st_size:
        raise ValueError("empty file")
    with (
        path.open("rb") as source,
        mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as buf,
    ):
        start = buf.find(SIGNATURE)
        if start < 0:
            raise ValueError("missing Blackbox signature")
        while start >= 0:
            following = buf.find(SIGNATURE, start + len(SIGNATURE))
            end = following if following >= 0 else len(buf)
            pos = start
            headers = {}
            while pos < end and buf[pos : pos + 2] == b"H ":
                nl = buf.find(b"\n", pos, min(end, pos + 16384))
                if nl < 0:
                    break
                key, sep, value = buf[pos + 2 : nl].partition(b":")
                if not sep:
                    break
                headers[key.decode("utf8", "replace").strip()] = value.decode(
                    "utf8", "replace"
                ).strip()
                pos = nl + 1
            yield Session(start, end, headers, pos)
            start = following


def nominal_hz(h: dict[str, str]) -> float | None:
    try:
        p = h["P interval"]
        divisor = 1 / Fraction(p) if "/" in p else int(p) or int(h["I interval"])
        period = int(h["looptime"]) * int(h.get("pid_process_denom", "1")) * divisor
        return float(1_000_000 / period) if period > 0 else None
    except (KeyError, ValueError, ZeroDivisionError, OverflowError):
        return None


# Only keys whose zero unambiguously disables a function are marked disabled.
PARAMETERS = {
    "rollPID": "P,I,D",
    "pitchPID": "P,I,D",
    "yawPID": "P,I,D",
    "rates": "raw",
    "debug_mode": "enum",
    "motorOutput": "raw",
    "ff_weight": "raw",
    "motor_poles": "poles",
    "gyro_lpf1_static_hz": "Hz",
    "dterm_lpf1_static_hz": "Hz",
    "tpa_rate": "%",
    "tpa_breakpoint": "raw",
    "iterm_relax": "enum",
    "use_integrated_yaw": "bool",
    "blackbox_high_resolution": "bool",
}
LEGACY = {
    "rollPID",
    "pitchPID",
    "yawPID",
    "rates",
    "debug_mode",
    "motorOutput",
    "tpa_breakpoint",
}


def parameters(session: Session) -> dict:
    result = {}
    for key, unit in PARAMETERS.items():
        value = session.headers.get(key)
        if session.family == "unknown" or (
            session.family == "3.1.x" and key not in LEGACY
        ):
            state = "unsupported"
        elif value is None:
            state = "missing"
        elif not re.fullmatch(r"-?\d+(,-?\d+)*", value):
            state = "invalid"
        elif value == "0" and (unit == "bool" or key == "iterm_relax"):
            state = "disabled"
        elif all(int(item) == 0 for item in value.split(",")):
            state = "zero"
        else:
            state = "present"
        result[key] = {"raw": value, "unit": unit, "state": state}
    return result


def scale(name: str, session: Session) -> tuple[float, str]:
    if name == "time":
        return 1, "us"
    if session.family == "unknown":
        return 1, "raw"
    if name == "setpoint[3]" and session.family == "2025.12.x":
        return 0.1, "%"
    if re.fullmatch(r"(gyroADC|gyroUnfilt|setpoint)\[[012]\]", name):
        resolution = session.headers.get("blackbox_high_resolution", "0")
        if resolution in {"0", "1"}:
            return (0.1 if resolution == "1" else 1), "deg/s"
    if name.startswith("eRPM["):
        return 1, "raw_eRPM"
    return 1, "raw"
