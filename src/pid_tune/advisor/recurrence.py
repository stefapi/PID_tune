"""Check whether exploratory trials recur on other logs of the same profile."""

from collections import defaultdict
from dataclasses import dataclass

from ..blackbox.firmware import advisor_supported
from ..storage.profiles import live_flights
from . import inspect_session
from .gains import configuration


@dataclass(frozen=True)
class Trial:
    current: int
    value: int
    lower: int
    upper: int
    unit: str
    reason: str
    axes: tuple[str, ...]
    peak: str

    def matches(self, other):
        # A change in the leading axis alone does not change a shared trial.
        return (
            other is not None
            and self.peak in ("unchanged", "axis_changed")
            and other.peak in ("unchanged", "axis_changed")
            and self.current == other.current
            and self.value == other.value
            and self.lower == other.lower
            and self.upper == other.upper
            and self.unit == other.unit
            and self.reason == other.reason
            and self.axes == other.axes
        )


def extract(plan):
    peaks = plan.get("robustness", {}).get("targets", {})
    trials = {}
    for row in (*plan["gains"]["rows"], *plan["filters"]["stages"], plan["advanced"]):
        if h := row.get("hypothesis"):
            key = h["parameter"]
            trials[key] = Trial(
                h["current"],
                h["value"],
                h["lower"],
                h["upper"],
                h["unit"],
                h["reason"],
                tuple(h["axes"]),
                peaks.get(key, "untested"),
            )
    return trials


@dataclass(frozen=True)
class Reading:
    key: tuple[str, int]
    label: str
    issue: str
    trials: dict[str, Trial]


@dataclass(frozen=True)
class Review:
    active: Reading
    others: list[Reading]

    def support(self, parameter):
        """One vote per other file. Every eligible session must agree."""
        ref = self.active.trials[parameter]
        votes = defaultdict(list)
        for row in self.others:
            if not row.issue:
                votes[row.key[0]].append(ref.matches(row.trials.get(parameter)))
        return sum(all(v) for v in votes.values()), len(votes)


def exclusion(a, b):
    if (
        not a.uid
        or a.uid != b.uid
        or not a.snapshot
        or a.snapshot != b.snapshot
        or a.poles != b.poles
    ):
        return "hardware"
    if a.key != b.key and a.key[0] == b.key[0]:
        return "same_file"
    if not advisor_supported(b.log) or any(
        not a.log.get(k) or a.log[k] != b.log.get(k)
        for k in ("firmware", "board", "nominal_hz", "family")
    ):
        return "firmware"
    if not b.log.get("capabilities", {}).get("clock_valid"):
        return "clock"
    if not b.log.get("free_flight_ranges"):
        return "acro"
    if configuration(a.log) != configuration(b.log):
        return "settings"
    return ""


def review(cache, sessions, active, progress=None, *, cancelled=lambda: False):
    flights = {f.key: f for f in live_flights(cache, sessions)}
    reference = flights.pop(active)

    def read(flight, index):
        if cancelled():
            raise InterruptedError
        log = flight.log
        if progress:
            progress(index, len(flights) + 1, log["file"])
        issue = exclusion(reference, flight)
        trials = {}
        if not issue:
            report, _ = inspect_session(cache, log, cancelled)
            trials = extract(report["plan"])
        return Reading(flight.key, f"{log['file']} · {log['index']}", issue, trials)

    first = read(reference, 1)
    if not first.trials:
        return Review(first, [])
    return Review(first, [read(f, i) for i, f in enumerate(flights.values(), 2)])
