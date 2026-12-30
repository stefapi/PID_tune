"""Descriptive peak sensitivity, never an exclusion mask for the Advisor."""

from dataclasses import dataclass
from math import sqrt

import numpy as np

from ..blackbox.settings import AXES

RADIUS_US = 150_000
MOTORS = [f"motor[{i}]" for i in range(8)]


@dataclass
class Energy:
    count: int = 0
    signal: float = 0
    error: float = 0

    def add(self, signal, error, mask):
        x, e = signal[mask], error[mask]
        self.count += len(x)
        self.signal += float(np.sum(x * x))
        self.error += float(np.sum(e * e))

    def report(self):
        return {
            "frames": self.count,
            "rms_dps": round(sqrt(self.error / self.count), 3) if self.count else None,
            "relative_pct": round(100 * sqrt(self.error / self.signal), 2)
            if self.signal
            else None,
        }


def pieces(batches, segments):
    """Split at every state or continuity boundary, even inside a record batch."""
    pending = iter(segments)
    seg = next(pending, None)
    offset = 0
    for batch in batches():
        if seg is None:
            break
        end = offset + len(batch)
        while seg and seg["start"] < end:
            first, stop = max(offset, seg["start"]), min(end, seg["end"])
            yield seg, first, batch.slice(first - offset, stop - first)
            if seg["end"] > end:
                break
            seg = next(pending, None)
        offset = end


def measure(batches, segments, first_us, limits):
    eligible = [s for s in segments if s["excluded"] in (None, "angle")]
    if not eligible:
        return {}
    full: dict = {}
    outside: dict = {}
    peaks: dict = {}
    # Revisit the projected batches to include both sides of the global peak.
    # Accumulating the residual directly avoids subtracting two large energies.
    for residual in (False, True):
        for seg, first, block in pieces(batches, eligible):
            times = block.column("time").to_numpy()
            for i, axis in enumerate(AXES):
                key = seg["mode"], axis
                command, gyro = f"setpoint[{i}]", f"gyroADC[{i}]"
                if command not in block.schema.names or gyro not in block.schema.names:
                    continue
                x = block.column(command).to_numpy(zero_copy_only=False).astype(float)
                e = x - block.column(gyro).to_numpy(zero_copy_only=False)
                valid = np.isfinite(e)
                if not residual:
                    if not valid.any():
                        continue
                    full.setdefault(key, Energy()).add(x, e, valid)
                    absolute = np.where(valid, np.abs(e), -1)
                    j = int(absolute.argmax())
                    if key not in peaks or absolute[j] > peaks[key]["absolute_dps"]:
                        peaks[key] = {
                            "frame": first + j,
                            "at_us": int(times[j]),
                            "absolute_dps": float(absolute[j]),
                            "segment_start": seg["start"],
                            "motor_limit_frames": None,
                        }
                    continue
                if key not in peaks:
                    continue
                peak = peaks[key]
                if seg["start"] == peak["segment_start"]:
                    a = int(times.searchsorted(peak["at_us"] - RADIUS_US))
                    b = int(times.searchsorted(peak["at_us"] + RADIUS_US, side="right"))
                    if a < b:
                        peak.setdefault("first", first + a)
                        peak["stop"] = first + b
                        valid[a:b] = False
                        motors = [k for k in MOTORS if k in block.schema.names]
                        if limits and motors:
                            samples = np.stack(
                                [
                                    block.column(k)
                                    .slice(a, b - a)
                                    .to_numpy(zero_copy_only=False)
                                    for k in motors
                                ]
                            )
                            high = (samples >= limits["max"]).any(axis=0)
                            if np.isfinite(samples).any():
                                peak["motor_limit_frames"] = (
                                    peak["motor_limit_frames"] or 0
                                ) + int(high.sum())
                outside.setdefault(key, Energy()).add(x, e, valid)
    report: dict = {}
    for (mode, axis), peak in peaks.items():
        peak["relative_s"] = round((peak["at_us"] - first_us) / 1e6, 6)
        report.setdefault(mode, {})[axis] = {
            "full": full[mode, axis].report(),
            "outside_peak": outside[mode, axis].report(),
            "peak": peak,
        }
    return report
