"""Blackbox session boundaries and conservative, firmware-aware metadata."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from pathlib import Path

from .firmware import ADVISOR_FAMILIES, BF4_REVISIONS, TRYP, revision_key, tryp_stride
from .settings import resolve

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
        if tryp_stride(self.headers):
            return TRYP
        revision = self.headers.get("Firmware revision", "")
        if family := BF4_REVISIONS.get(revision_key(revision)):
            return family
        for prefix in ("3.1.", "2025.12."):
            if revision.startswith("Betaflight " + prefix):
                return prefix + "x"
        return "unknown"


def sessions(path: Path) -> Iterator[Session]:
    size = path.stat().st_size
    if not size:
        raise ValueError("empty file")
    with path.open("rb") as source:
        starts: list[int] = []
        tail = b""
        while block := source.read(1024**2):
            data = tail + block
            base = source.tell() - len(data)
            starts.extend(base + m.start() for m in re.finditer(SIGNATURE, data))
            tail = data[1 - len(SIGNATURE) :]
        if not starts:
            raise ValueError("missing Blackbox signature")
        for i, start in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else size
            source.seek(start)
            pos = start
            headers = {}
            while pos < end:
                line = source.readline(min(16384, end - pos))
                if not line.startswith(b"H ") or not line.endswith(b"\n"):
                    break
                key, sep, value = line[2:].partition(b":")
                if not sep:
                    break
                headers[key.decode("utf8", "replace").strip()] = value.decode(
                    "utf8", "replace"
                ).strip()
                pos = source.tell()
            yield Session(start, end, headers, pos)


def nominal_hz(h: dict[str, str]) -> float | None:
    try:
        p = h["P interval"]
        divisor = 1 / Fraction(p) if "/" in p else int(p) or int(h["I interval"])
        divisor = tryp_stride(h) or divisor
        period = int(h["looptime"]) * int(h.get("pid_process_denom", "1")) * divisor
        return float(1_000_000 / period) if period > 0 else None
    except KeyError, ValueError, ZeroDivisionError, OverflowError:
        return None


def parameters(session: Session) -> dict:
    return resolve(session.headers, session.family)


def start_datetime(session: Session) -> str | None:
    raw = session.headers.get("Log start datetime", "")
    try:
        return datetime.fromisoformat(raw).isoformat()
    except ValueError:
        return None


def resolution(session: Session) -> str | None:
    if session.family == "4.3.x":
        # 4.3.1 writes integer rates without a high-resolution setting.
        return (
            "0" if session.headers.get("blackbox_high_resolution", "0") == "0" else None
        )
    default = "0" if session.family == "3.1.x" else None
    return session.headers.get("blackbox_high_resolution", default)


def scale(name: str, session: Session) -> tuple[float, str]:
    if name == "time":
        return 1, "us"
    if session.family == "unknown":
        return 1, "raw"
    if name == "setpoint[3]" and session.family in ADVISOR_FAMILIES | {TRYP}:
        return 0.1, "%"
    if re.fullmatch(r"(gyroADC|gyroUnfilt|setpoint)\[[012]\]", name):
        mode = resolution(session)
        if mode in {"0", "1"}:
            return (0.1 if mode == "1" else 1), "deg/s"
    if name.startswith("eRPM["):
        return 1, "raw_eRPM"
    return 1, "raw"
