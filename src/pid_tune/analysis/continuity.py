"""Reconcile logged loop counters with the I/P sampling schedule."""

from dataclasses import dataclass
from fractions import Fraction

import numpy as np
import pyarrow as pa

from ..blackbox.firmware import tryp_stride


@dataclass
class Schedule:
    interval: int
    rank: np.ndarray
    recorded: np.ndarray

    @classmethod
    def from_headers(cls, headers: dict[str, str]) -> Schedule | None:
        try:
            period = int(headers["I interval"])
            if stride := tryp_stride(headers):
                # Native counter sequence 0..31, 512..543, ... . Rank the
                # recorded samples, preserving skips and unexpected counters.
                cycle = period * stride
                recorded = np.arange(cycle) < period
                return cls(cycle, np.cumsum(recorded), recorded)
            p = headers["P interval"]
            if not 1 <= period <= 65535:
                return None
            if p == "0":
                p = str(period)  # I frames only
            rate = Fraction(p) if "/" in p else Fraction(1, int(p))
            if not 0 < rate <= 1 or rate.denominator > 65535:
                return None
        except KeyError, ValueError, ZeroDivisionError:
            return None
        # Same phase as the increment predictor, restarted at every I frame.
        n, d = rate.numerator, rate.denominator
        recorded = (np.arange(period) + n - 1) % d < n
        return cls(period, np.cumsum(recorded), recorded)

    def advances(self, loops: np.ndarray) -> np.ndarray:
        cycles, index = np.divmod(loops, self.interval)
        aligned = self.recorded[index]
        advances = np.diff(cycles * self.rank[-1] + self.rank[index])
        advances[~(aligned[:-1] & aligned[1:])] = 0
        return advances


class Continuity:
    def __init__(self, headers: dict[str, str], breaks: set[int], resumes: set[int]):
        self.schedule = Schedule.from_headers(headers)
        self.last_loop: int | None = None
        self.breaks = breaks
        self.resumes = resumes
        self.pending = iter(sorted((breaks | resumes) - {0}))
        self.next_cut = next(self.pending, None)
        self.interruptions: list[dict] = []
        self.missing = 0
        self.returns = 0
        self.duplicates = 0

    def boundaries(
        self,
        batch: pa.RecordBatch,
        offset: int,
        delta: np.ndarray,
        period: float | None,
    ) -> np.ndarray:
        boundary = delta <= 0
        if period:
            boundary |= delta > 1.5 * period
        steps = None
        advances = None
        if "loopIteration" in batch.schema.names:
            loops = batch.column("loopIteration").to_numpy()
            previous = self.last_loop if self.last_loop is not None else int(loops[0])
            steps = np.diff(loops, prepend=previous)
            self.last_loop = int(loops[-1])
            boundary |= steps <= 0
            if self.schedule:
                advances = self.schedule.advances(np.r_[previous, loops])
                boundary |= advances != 1
        if not offset:
            boundary[0] = False
        while self.next_cut is not None and self.next_cut < offset + len(delta):
            boundary[self.next_cut - offset] = True
            self.next_cut = next(self.pending, None)
        for i in np.flatnonzero(boundary):
            frame = int(i) + offset
            reasons = []
            missing = None
            if frame in self.breaks:
                reasons.append("damage")
            if frame in self.resumes:
                reasons.append("logging_resume")
            if delta[i] <= 0:
                reasons.append("clock_return" if delta[i] < 0 else "duplicate_time")
            elif period and delta[i] > 1.5 * period:
                reasons.append("time_gap")
            if steps is not None:
                if steps[i] < 0:
                    reasons.append("counter_return")
                    self.returns += 1
                elif steps[i] == 0:
                    reasons.append("duplicate_counter")
                    self.duplicates += 1
                elif advances is not None and frame not in self.resumes:
                    if advances[i] > 1:
                        missing = int(advances[i]) - 1
                        reasons.append("missing_frames")
                        self.missing += missing
                    elif advances[i] <= 0:
                        reasons.append("unexpected_counter")
            self.interruptions.append(
                {
                    "frame": frame,
                    "delta_us": int(delta[i]),
                    "loop_delta": int(steps[i]) if steps is not None else None,
                    "reasons": reasons,
                    "missing_frames": missing,
                }
            )
        return boundary

    def report(self) -> dict:
        available = self.last_loop is not None
        return {
            "interruptions": self.interruptions,
            "loop_counter_returns": self.returns if available else None,
            "duplicate_loops": self.duplicates if available else None,
            "missing_frames": self.missing if available and self.schedule else None,
            "logging_pauses": sum(
                1 for item in self.interruptions if "logging_resume" in item["reasons"]
            ),
        }
