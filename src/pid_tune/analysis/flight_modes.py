"""Classify RC activation masks independently of signal availability."""

import re
from collections import defaultdict

import numpy as np
import pyarrow as pa

from ..blackbox.firmware import BF4, TRYP
from ..blackbox.headers import Session

STATE_FIELDS = [
    "flightModeFlags",
    "failsafePhase",
    "rxSignalReceived",
    "rxFlightChannelsValid",
]

LOGGING_RESUME, DISARM, FLIGHT_MODE = 14, 15, 30
ARM, ANGLE, HORIZON, CHIRP = 1, 2, 4, 64

# Betaflight rc_modes.h, low 32 bits logged in slow frames.
# 3.1.5 predates the ANTIGRAVITY entry. In particular bit 6 is NOT CHIRP.
MODERN_ASSIST = sum(1 << n for n in (3, 4, 5, 7, 8, 9, 10, 16, 24, 25, 30))
# 4.3.1 / 4.5.1 rc_modes.h: bit 6 is FAILSAFE, bit 7 GPS rescue.
BF4_ASSIST = sum(1 << n for n in (3, 4, 5, 6, 7, 9, 10, 13, 21, 22, 27, 31))
LEGACY_ASSIST = sum(1 << n for n in (3, 4, 5, 6, 9, 10, 11, 16, 17, 20, 21, 26, 28, 29))


def classify(flags: int, family: str, assist_mask: int) -> tuple[str, bool]:
    if flags < 0 or family == "unknown":
        return "unknown", False
    if family == TRYP and flags not in (0, ARM):
        return "unknown", False
    modern = family == "2025.12.x"
    chirp = modern and bool(flags & CHIRP)
    if flags & (ANGLE | HORIZON) == (ANGLE | HORIZON):
        return "ambiguous", chirp
    if flags & assist_mask:
        return "assisted", chirp
    if flags & ANGLE:
        return "angle", chirp
    if flags & HORIZON:
        return "horizon", chirp
    return "acro", chirp


class FlightModes:
    def __init__(self, session: Session, events: list[dict]):
        self.family = session.family
        self.assist_mask = MODERN_ASSIST
        if self.family in BF4:
            self.assist_mask = BF4_ASSIST
        elif self.family == "3.1.x":
            self.assist_mask = LEGACY_ASSIST
            # ANTIGRAVITY was inserted after BARO starting with 3.1.7.
            patch = re.match(
                r"Betaflight 3\.1\.(\d{1,3})", session.headers["Firmware revision"]
            )
            if not patch:
                self.family = "unknown"
            elif int(patch[1]) >= 7:
                self.assist_mask = (LEGACY_ASSIST & 15) | ((LEGACY_ASSIST & ~15) << 1)
        self.segments: list[dict] = []
        self.events: dict[int, list[dict]] = defaultdict(list)
        for event in events:
            if event["type"] in (LOGGING_RESUME, DISARM, FLIGHT_MODE):
                self.events[event["frame"]].append(event)
        self.pending = iter(sorted(self.events))
        self.next_event = next(self.pending, None)
        self.disarmed = False
        self.expected: int | None = None

    def add(
        self,
        batch: pa.RecordBatch,
        offset: int,
        boundary: np.ndarray,
        times: np.ndarray,
    ) -> np.ndarray:
        """Return trusted flags. A transition splits even adjacent Acro runs."""
        names = batch.schema.names
        flags = np.full(len(times), -1, dtype=np.int64)
        if "flightModeFlags" in names and self.family != "unknown":
            flags[:] = batch.column("flightModeFlags").fill_null(-1).to_numpy()
        unsafe = np.zeros(len(times), dtype=bool)
        for name in STATE_FIELDS[1:]:
            if self.family in BF4 | {TRYP} and name not in names:
                unsafe[:] = True
            if name in names:
                unsafe |= batch.column(name).fill_null(-1).to_numpy() != (
                    0 if name == "failsafePhase" else 1
                )
        cuts = boundary.copy()
        cuts[1:] |= (flags[1:] != flags[:-1]) | (unsafe[1:] != unsafe[:-1])
        while self.next_event is not None and self.next_event < offset + len(times):
            cuts[self.next_event - offset] = True
            self.next_event = next(self.pending, None)
        left = 0
        for right in [*(np.flatnonzero(cuts[1:]) + 1).tolist(), len(times)]:
            start = offset + left
            raw = int(flags[left])
            for event in self.events.get(start, ()):
                if event["type"] == DISARM:
                    self.disarmed = True
                elif event["type"] == FLIGHT_MODE:
                    self.expected = event["data"]["new_flags"]
                else:
                    self.expected = None
            if raw == self.expected:
                self.expected = None
            if raw >= 0 and not raw & ARM:
                self.disarmed = False
            mask = raw if self.expected is None else -1
            if self.disarmed and mask >= 0:
                mask &= ~ARM
            flags[left:right] = mask
            mode, chirp = classify(mask, self.family, self.assist_mask)
            armed = bool(mask & ARM) if mask >= 0 else None
            if armed is None:
                reason = "unknown_state"
            elif not armed:
                reason = "disarmed"
            elif unsafe[left]:
                reason = "failsafe_or_rx"
            elif chirp:
                reason = "chirp_requested"
            elif mode != "acro":
                reason = mode
            else:
                reason = None
            state = {
                "flags": raw if raw >= 0 else None,
                "mode": mode,
                "armed": armed,
                "chirp_requested": chirp if mask >= 0 else None,
                "rx_or_failsafe_issue": bool(unsafe[left]),
                "excluded": reason,
            }
            prev = self.segments[-1] if self.segments else None
            if prev and not cuts[left] and all(prev[k] == v for k, v in state.items()):
                prev.update(end=offset + right, last_us=int(times[right - 1]))
            else:
                self.segments.append(
                    {
                        **state,
                        "start": start,
                        "end": offset + right,
                        "start_us": int(times[left]),
                        "last_us": int(times[right - 1]),
                    }
                )
            left = right
        return flags

    def report(self, clock_error: str | None, sweeps: list[dict] | None) -> dict:
        free = []
        confirmed = iter(sweeps or [])
        sweep = next(confirmed, None)
        for segment in self.segments:
            while sweep and sweep["end"] <= segment["start"]:
                sweep = next(confirmed, None)
            # A change in an auxiliary switch can split one sweep into several segments.
            segment["chirp_confirmed"] = None
            if segment["chirp_requested"] and sweeps is not None:
                segment["chirp_confirmed"] = bool(
                    sweep
                    and sweep["start"] <= segment["start"]
                    and segment["end"] <= sweep["end"]
                )
            if segment["excluded"] is None:
                if clock_error:
                    segment["excluded"] = clock_error
                else:
                    free.append([segment["start"], segment["end"]])
        report = {
            "flight_segments": self.segments,
            "free_flight_ranges": free,
            "free_flight_frames": sum(b - a for a, b in free),
        }
        if self.family in BF4:
            report["angle_ranges"] = [
                [s["start"], s["end"]]
                for s in self.segments
                if s["excluded"] == "angle" and not clock_error
            ]
        return report
