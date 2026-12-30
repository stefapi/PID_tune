"""Descriptive Acro diagnostics. Thresholds are experimental, never tuning rules."""

from collections import defaultdict
from dataclasses import dataclass, replace

import numpy as np

from pid_tune import i18n

from ..blackbox.settings import AXES
from ..storage.profiles import rpm_view
from . import events, filtering, noise, regimes
from .explorer import Traces

PROFILE = "acro-diagnostics-v1"
FAMILIES = ("control", "filter", "mechanical", "authority", "throttle")


@dataclass(frozen=True)
class Proof:
    first: int
    stop: int
    anchor: int
    at_us: int
    detail: str
    magnitude: float
    event: events.Event | None = None
    row: int = 0
    column: int = 0
    motor: str = ""
    group: int = 0
    width_hz: float | None = None


@dataclass(frozen=True)
class Card:
    family: str
    axis: str
    rule: str
    regime: str
    count: int
    eligible: int
    unit: str
    proofs: tuple[Proof, ...]
    limited: bool
    method: str = PROFILE

    @property
    def severity(self):
        return "isolated" if self.count == 1 else "repeated"

    @property
    def confidence(self):
        return "limited" if self.limited else "measured"

    @property
    def key(self):
        return f"{self.method}/{self.family}/{self.axis}/{self.rule}/{self.regime}"


@dataclass(frozen=True)
class Spectral:
    source: str
    windows: noise.Noise
    conditions: regimes.Conditions
    pair: filtering.FilterResponse | None
    gas_tested: bool = False


@dataclass(frozen=True)
class Report:
    cards: tuple[Card, ...]
    coverage: dict[tuple[str, str], str]
    spectra: dict[str, Spectral]
    event_status: str


def _proof(e, detail, magnitude):
    return Proof(*e.view, e.anchor, e.at_us, detail, float(magnitude), e)


def transverse(data, e):
    """Compare uncommanded axes only in the last 150 ms before an Acro stop."""
    i = AXES.index(e.axis)
    start = e.view[0]
    times = data.time[start : e.anchor]
    if not len(times) or int(times[0]) > e.at_us - 150000:
        return []
    sl = slice(start + times.searchsorted(e.at_us - 150000), e.anchor)
    primary = f"gyroADC[{i}]"

    def qualified(key):
        return key in data.channels and data.channels[key].unit == "deg/s"

    def rms(key):
        return float(np.sqrt(np.mean(np.square(data.values[key][sl], dtype=float))))

    if not qualified(primary):
        return []
    main = rms(primary)
    if not np.isfinite(main) or main < 150:
        return []
    details = []
    for j, axis in enumerate(AXES):
        cmd, gyro = f"setpoint[{j}]", f"gyroADC[{j}]"
        if (
            j != i
            and qualified(cmd)
            and qualified(gyro)
            and np.max(abs(data.values[cmd][sl])) <= 40
        ):
            value = rms(gyro)
            if np.isfinite(value) and value >= 0.2 * main:
                details.append(
                    i18n.text(
                        "Transverse response {0} {1} / {2} °/s RMS before stopping"
                    ).format(f"{axis}", f"{value:.1f}", f"{main:.1f}")
                )
    return details


def _control(e, data=None):
    r = e.response
    details = transverse(data, e) if data is not None else []
    if r.rebound:
        details.append(
            i18n.text("Rebound candidate {0} °/s at {1} ms").format(
                f"{r.inverse_dps:.1f}", f"{r.inverse_ms:.1f}"
            )
        )
    trace = r.trace
    inside = (trace.time_ms >= 0) & (trace.time_ms < r.duration_ms)
    ms = trace.time_ms[inside]
    error = (trace.gyro - trace.target)[inside]
    if r.complete:
        tail = error[ms >= 210]
        if len(tail) and (np.all(tail > 20) or np.all(tail < -20)):
            details.append(
                i18n.text("Persistent error · medium {0} °/s over last 40 ms").format(
                    f"{np.mean(tail):+.1f}"
                )
            )
        if r.settled_ms is not None and r.settled_ms > 150:
            details.append(
                i18n.text("Late stabilization at {0} ms").format(f"{r.settled_ms:.1f}")
            )
    # Count alternating excursions of the tracking error, not zero crossings of noise.
    strong = np.flatnonzero(abs(error) >= 20)
    turns = strong[1:][np.diff(np.sign(error[strong])) != 0]
    if len(turns) >= 3 and np.ptp(ms[turns]) >= 20:
        details.append(
            i18n.text("{0} alternations of error beyond ±20 °/s").format(
                f"{len(turns)}"
            )
        )
    if details:
        return _proof(e, " · ".join(details) + f" · RMS {r.rms:.1f} °/s", r.rms)


def _authority(e):
    r = e.response
    if r.contacts:
        c = max(r.contacts, key=lambda c: c.end_ms - c.start_ms)
        side = (
            i18n.text("low", context="diagnostics")
            if c.side == "low"
            else i18n.text("high")
        )
        duration = c.end_ms - c.start_ms
        return _proof(
            e,
            (
                i18n.text("{0} · {1} limit during {2} ms · margin {3} %").format(
                    f"{c.motor}", f"{side}", f"{duration:.1f}", f"{c.minimum:.2f}"
                )
            )
            + (i18n.text(" · several simultaneous motors") if r.simultaneous else ""),
            duration,
        )


def temporal(items, axis, data=None):
    groups = defaultdict(list)
    for e in items:
        if e.axis != axis:
            continue
        gas = e.gas.state if e.gas else "unknown"
        if e.kind == "stop" and e.response:
            state = "full" if e.response.complete else "partial"
            groups["control", state, gas].append(_control(e, data))
            if e.response.margin is not None:
                groups["authority", state, gas].append(_authority(e))
        if e.kind == "reverse" and e.gyro_delay_ms is not None:
            delay = e.gyro_delay_ms
            groups["control", "reverse", gas].append(
                _proof(
                    e,
                    (
                        i18n.text("Inversion of gyro after {0} ms").format(
                            f"{delay:.1f}"
                        )
                    ),
                    delay,
                )
                if delay > 50
                else None
            )
    cards = []
    for (family, rule, gas), cases in groups.items():
        hits = tuple(p for p in cases if p)
        if hits:
            cards.append(
                Card(
                    family,
                    axis,
                    rule,
                    gas,
                    len(hits),
                    len(cases),
                    "ms" if family == "authority" or rule == "reverse" else "°/s RMS",
                    hits,
                    rule == "partial"
                    or gas == "unknown"
                    or any(p.event.partial for p in hits),
                )
            )
    return cards, {
        family: sum(len(v) for k, v in groups.items() if k[0] == family)
        for family in ("control", "authority")
    }


def throttle(items, axis, baseline):
    """Quiet-window power is context, not an automatically matched maneuver."""
    if baseline is None:
        return [], 0
    groups = defaultdict(list)
    for e in items:
        for b in e.bands:
            if b.axis != axis or b.reason:
                continue
            before, after = b.gyro
            cmd0, cmd1 = b.target
            hit = None
            if (
                after >= max(25, 4 * before, 4 * baseline)
                and max(cmd0, cmd1) <= after / 4
            ):
                hit = _proof(
                    e,
                    (
                        i18n.text(
                            "Gyro {0} → {1} · setpoint {2} → {3} · background {4} (°/s)²"
                        ).format(
                            f"{before:.2f}",
                            f"{after:.2f}",
                            f"{cmd0:.2f}",
                            f"{cmd1:.2f}",
                            f"{baseline:.2f}",
                        )
                    ),
                    after,
                )
            groups["rise" if e.direction > 0 else "fall"].append(hit)
    cards = []
    for rule, cases in groups.items():
        hits = tuple(p for p in cases if p)
        if hits:
            cards.append(
                Card(
                    "throttle",
                    axis,
                    rule,
                    "gas",
                    len(hits),
                    len(cases),
                    "(°/s)²",
                    hits,
                    True,
                )
            )
    return cards, sum(map(len, groups.values()))


def background(time, gyro, command, gas, ranges, rate, items, cancelled):
    if gas is None or command is None or rate < 180:
        return None
    _, powers = quiet_windows(time, gyro, command, gas, ranges, rate, items, cancelled)
    return float(np.percentile(powers, 75)) if len(powers) >= 8 else None


def quiet_windows(time, gyro, command, gas, ranges, rate, items, cancelled):
    """Independent windows away from all throttle changes, including rejected ones."""
    n = noise.spectra(time, gyro, rate, ranges, cancelled=cancelled)
    excluded = np.zeros(len(time), bool)
    for e in items:
        if e.kind == "throttle":
            excluded[slice(*e.view)] = True
    rows = []
    last = 0
    for i, a in enumerate(n.starts):
        sl = slice(a, a + n.size)
        if (
            a >= last
            and not excluded[sl].any()
            and np.ptp(gas[sl]) < 10
            and np.min(gas[sl]) >= 0
            and np.max(gas[sl]) <= 100
            and abs(command[sl]).max() <= 40
        ):
            rows.append(i)
            last = a + n.size
    levels = [gas[a : a + n.size].mean() for a in n.starts[rows]]
    return np.asarray(levels), n.band(20, 90)[rows]


def _window(spec, row, k, detail, value, motor="", group=0, width=None):
    n = spec.windows
    a = int(n.starts[row])
    return Proof(
        a,
        a + n.size,
        a + n.size // 2,
        int(n.centers_us[row]),
        detail,
        float(value),
        row=int(row),
        column=int(k),
        motor=motor,
        group=int(group),
        width_hz=width,
    )


def filter_tests(pair):
    f = pair.frequency
    valid = np.isfinite(pair.transfer)
    high = valid & (f >= 100) & (f <= 400)
    delay = np.isfinite(pair.delay_ms) & (f >= 20) & (f <= 90)
    # Require substantial input power as well as coherence for weak attenuation.
    high &= pair.before >= max(1e-12, float(np.max(pair.before, initial=0)) * 1e-4)
    for rule, mask, values, unit in (
        ("attenuation", high, pair.attenuation_db, "dB"),
        ("delay", delay, pair.delay_ms, "ms"),
    ):
        hit = mask & ((values <= 3) if rule == "attenuation" else (values >= 5))
        yield rule, mask, values, unit, hit


def filter_cards(axis, spec):
    pair = spec.pair
    if pair is None:
        return [], 0
    f = pair.frequency
    cards = []
    tested = 0
    for rule, mask, values, unit, hit in filter_tests(pair):
        tested += int(mask.sum())
        bins = np.flatnonzero(hit)
        if not len(bins):
            continue
        proofs = []
        for k in bins:
            row = pair.rows[np.argmax(spec.windows.psd[pair.rows, k])]
            proofs.append(
                _window(
                    spec,
                    row,
                    k,
                    (
                        i18n.text("{0} Hz · attenuation {1} dB · coherence {2}").format(
                            f"{f[k]:.1f}",
                            f"{pair.attenuation_db[k]:.2f}",
                            f"{pair.coherence[k]:.3f}",
                        )
                    )
                    + (
                        (
                            i18n.text(" · apparent delay {0} ms").format(
                                f"{values[k]:.2f}"
                            )
                        )
                        if rule == "delay"
                        else ""
                    ),
                    values[k],
                )
            )
        cards.append(
            Card(
                "filter",
                axis,
                rule,
                "mixed",
                len(bins),
                int(mask.sum()),
                unit,
                tuple(proofs),
                len(bins) < 3,
            )
        )
    return cards, tested


def mechanical_cards(axis, spec, cancelled, *, rpm):
    n = spec.windows
    cond = spec.conditions
    cards = []
    tested = False
    maps = [] if rpm else [("gas", "")]
    if rpm and cond.poles:
        maps.extend(("rpm", motor) for motor in cond.electrical)
    by_rank = defaultdict(list)
    for mode, motor in maps:
        if cancelled():
            raise InterruptedError
        try:
            grid = regimes.regime_map(n, cond, mode, motor)
        except ValueError:
            continue
        if sum(bool(len(m)) for m in grid.members) < 4 or len(n.frequency) < 32:
            continue
        tested = True
        for peak in regimes.persistent_peaks(grid, n.frequency):
            if mode == "rpm" and not peak.rank:
                continue
            by_rank[peak.rank].append((peak, grid, motor))
    for rank, tracks in by_rank.items():
        # Similar speeds may associate the same ridge with several motors.
        # Keep all hypotheses, report the support of the best single track.
        tracks.sort(key=lambda t: (len(t[0].groups), t[0].prominence_db), reverse=True)
        best = tracks[0][0]
        proofs = []
        for peak, grid, motor in tracks:
            pos = int(grid.psd[peak.groups, peak.bins].argmax())
            group, k = peak.groups[pos], peak.bins[pos]
            rows = grid.members[group]
            row = rows[n.psd[rows, k].argmax()]
            detail = i18n.text(
                "{0} · {1} Hz · {2}/{3} classes · width {4} Hz · prominence {5} dB"
            ).format(
                f"{motor or i18n.text('Throttle')}",
                f"{n.frequency[k]:.1f}",
                f"{len(peak.groups)}",
                f"{peak.eligible}",
                f"{peak.width_hz:.1f}",
                f"{peak.prominence_db:.1f}",
            )
            proofs.append(
                _window(
                    spec,
                    row,
                    k,
                    detail,
                    peak.prominence_db,
                    motor,
                    group,
                    peak.width_hz,
                )
            )
        cards.append(
            Card(
                "mechanical",
                axis,
                f"h{rank}",
                "rpm" if rank else "gas",
                len(best.groups),
                best.eligible,
                "dB",
                tuple(proofs),
                True,
            )
        )
    return cards, tested


def analyze_session(
    cache,
    session,
    cancelled=lambda: False,
    *,
    eligible=lambda method, event: True,
    timeline=None,
):
    session = rpm_view(cache, session)
    timeline = timeline or events.analyze_session(cache, session, cancelled)
    items = tuple(e for e in timeline.events if eligible(timeline.method, e))
    ranges = session["free_flight_ranges"]
    cards = []
    coverage = {}
    spectral = {}
    rate = session.get("measured_hz")
    rotations = (
        Traces(
            cache / session["arrow"],
            session,
            [f"{field}[{j}]" for field in ("gyroADC", "setpoint") for j in range(3)],
        )
        if items
        else None
    )
    for i, axis in enumerate(AXES):
        if cancelled():
            raise InterruptedError
        temporal_cards, counts = temporal(items, axis, rotations)
        cards.extend(temporal_cards)
        for family, count in counts.items():
            coverage[family, axis] = (
                (i18n.text("{0} evaluable actions").format(f"{count}"))
                if count
                else i18n.text("No measurable maneuvers")
            )
        for family in ("filter", "mechanical", "throttle"):
            coverage[family, axis] = i18n.text("Free Acro or rate unavailable")
        if (
            not ranges
            or not rate
            or not 32 <= rate <= 100000
            or not session["capabilities"]["clock_valid"]
        ):
            continue
        gyro = f"gyroADC[{i}]"
        cmd = f"setpoint[{i}]"
        pair = filtering.gyro_channels(gyro, session)
        data = Traces(
            cache / session["arrow"],
            session,
            [gyro, cmd, *pair, *regimes.channels(session)],
        )
        if gyro not in data.channels or data.channels[gyro].unit != "deg/s":
            for family in ("filter", "mechanical", "throttle"):
                coverage[family, axis] = i18n.text("Unqualified Gyro")
            continue
        v = data.values
        baseline = background(
            data.time,
            v[gyro],
            v.get(cmd)
            if cmd in data.channels and data.channels[cmd].unit == "deg/s"
            else None,
            v.get("setpoint[3]"),
            ranges,
            rate,
            timeline.events,  # A rejected gesture is not a quiet reference.
            cancelled,
        )
        changes, total = throttle(items, axis, baseline)
        cards.extend(changes)
        coverage["throttle", axis] = (
            i18n.text("Insufficient or unknown background")
            if baseline is None
            else (
                i18n.text("{0} changes · background {1} (°/s)²").format(
                    f"{total}", f"{baseline:.2f}"
                )
            )
        )
        source = pair[0] if pair else gyro
        n = noise.spectra(data.time, v[source], rate, ranges, cancelled=cancelled)
        if not len(n.starts):
            coverage["filter", axis] = coverage["mechanical", axis] = i18n.text(
                "No valid window"
            )
            continue
        response = filtering.compare(n, v[source], v[gyro], cancelled) if pair else None
        spec = Spectral(
            source, n, regimes.conditions(n, session, v, cancelled), response
        )
        fixed, tested = mechanical_cards(axis, spec, cancelled, rpm=False)
        cards.extend(fixed)
        spectral[axis] = replace(spec, gas_tested=tested)
        filters, bins = filter_cards(axis, spec)
        cards.extend(filters)
        coverage["filter", axis] = (
            (i18n.text("{0} evaluable lines").format(f"{bins}"))
            if bins
            else (
                i18n.text("Pair gyro absent")
                if not pair
                else i18n.text("No qualified bin")
            )
        )
    return mechanical_report(cards, coverage, spectral, timeline.status, cancelled)


def refresh_rpm(report, poles, cancelled=lambda: False):
    """Reuse temporal proofs, filter pairs, FFTs and electrical telemetry."""
    cards = [
        c for c in report.cards if not (c.family == "mechanical" and c.regime == "rpm")
    ]
    spectral = {
        axis: replace(spec, conditions=replace(spec.conditions, poles=poles))
        for axis, spec in report.spectra.items()
    }
    return mechanical_report(
        cards, report.coverage.copy(), spectral, report.event_status, cancelled
    )


def mechanical_report(cards, coverage, spectral, status, cancelled):
    for axis, spec in spectral.items():
        mechanical, tested = mechanical_cards(axis, spec, cancelled, rpm=True)
        cards.extend(mechanical)
        coverage["mechanical", axis] = (
            (
                i18n.text("{0} windows · {1}").format(
                    f"{len(spec.windows.starts)}", f"{spec.source}"
                )
            )
            if tested or spec.gas_tested
            else i18n.text("Insufficient RPM classes")
        )
    cards.sort(
        key=lambda c: (FAMILIES.index(c.family), AXES.index(c.axis), c.rule, c.regime)
    )
    return Report(tuple(cards), coverage, spectral, status)
