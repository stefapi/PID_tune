"""Audit recorded steps and reconstruct paired evidence for independent review."""

from collections import Counter
from dataclasses import dataclass
from math import isfinite
from statistics import median

from ..analysis.before_after import compare
from ..analysis.chain import chain
from ..analysis.configuration import settings
from ..blackbox.settings import AXES
from ..storage.profiles import live_flights
from .filters import STAGES, envelope
from .gains import KEYS, Trial, configuration
from .rules import FIRMWARE, parameter


@dataclass(frozen=True)
class Step:
    value: int | None
    status: str
    changes: tuple[str, ...] = ()


def recorded_step(a, b, key):
    """Compare all recorded parameters, including individual PID components."""
    x, y = a.log, b.log
    p = parameter(y["parameters"], key)
    value = p.value if p.state == "present" else None
    if key.endswith("_static_hz"):
        stage = key.removesuffix("_static_hz")
        stages = [
            next((s for s in chain(log).stages if s.key == stage), None)
            for log in (x, y)
        ]
        if not all(s and s.modeled for s in stages):
            return Step(None, "dynamic")
    if (
        not a.uid
        or a.uid != b.uid
        or a.snapshot is None
        or a.snapshot != b.snapshot
        or a.poles != b.poles
    ):
        return Step(value, "hardware")
    if (
        any(
            not x.get(k) or x[k] != y.get(k)
            for k in ("firmware", "board", "nominal_hz")
        )
        or x.get("family") != FIRMWARE
        or y.get("family") != FIRMWARE
    ):
        return Step(value, "firmware")
    if value is None or parameter(x["parameters"], key).state != "present":
        return Step(value, "missing")
    rows = [r for r in settings(x, y) if r.group != "session"]
    changes = tuple(r.key for r in rows if r.status == "changed")
    if any(r.key != key for r in rows if r.status == "changed"):
        return Step(value, "multiple", changes)
    if any(
        r.status not in ("changed", "same")
        and not (r.a.state == r.b.state and r.a.state in ("missing", "unsupported"))
        for r in rows
    ):
        return Step(value, "incomplete", changes)
    if not any(r.key == key and r.status in ("same", "changed") for r in rows):
        return Step(value, "missing")
    if key.endswith("_static_hz"):
        sim = envelope(stages[0])
        if not sim["lower"] <= value <= sim["upper"]:
            return Step(value, "outside", changes)
    return Step(value, "isolated" if changes else "repeat", changes)


def audit(flights, active, key):
    reference = next(f for f in flights if f.key == active)
    counts = Counter(f.key[0] for f in flights)
    rows = {}
    for f in flights:
        step = recorded_step(reference, f, key)
        if f.key == active:
            step = Step(step.value, "active")
        elif f.key[0] == active[0] or counts[f.key[0]] > 1:
            step = Step(step.value, "duplicate")
        rows[f.key] = step
    return rows


def reviewed_trial(
    cache, sessions, axis, key, *, validation, minimum_pairs, cancelled=lambda: False
):
    """Rebuild one preassigned A/B trial. Never register or approve it here."""
    allowed = {KEYS[k].format(axis=axis) for k in ("P", "D", "D Max")} | {
        k + "_static_hz" for k in STAGES
    }
    if (
        axis not in AXES
        or key not in allowed
        or type(validation) is not bool
        or type(minimum_pairs) is not int
        or minimum_pairs < 1
    ):
        raise ValueError("Protocole ou paramètre incompatible.")
    a, b = live_flights(cache, sessions)
    if not a.key[0] or not b.key[0] or a.key[0] == b.key[0]:
        raise ValueError("Deux fichiers indépendants sont nécessaires.")
    step = recorded_step(a, b, key)
    if step.status != "isolated":
        raise ValueError(f"Changement non qualifiable · {step.status}")
    _, deltas = paired_measures(cache, sessions, axis, minimum_pairs, cancelled)
    return configuration(a.log), Trial(
        a.key[0], b.key[0], step.changes, step.value, deltas, validation
    )


def paired_measures(cache, sessions, axis, minimum_pairs, cancelled):
    """Same paired metrics for repeatability and single-change trials."""
    result = compare(cache, sessions, axis, cancelled=cancelled, margins=True)
    if result.count < minimum_pairs:
        raise ValueError(f"{result.count} gestes appariés sur {minimum_pairs} requis.")

    def metrics(side):
        if any(
            s.margin is None
            or not isfinite(s.margin)
            or s.margin <= 0
            or not isfinite(s.error)
            or s.noise is None
            or not isfinite(s.noise)
            or s.inverse_dps is None
            or not isfinite(s.inverse_dps)
            for s in side
        ):
            raise ValueError("Mesure manquante ou saturation moteur.")
        return {
            "error_rms": median(s.error for s in side),
            "rebound": median(s.inverse_dps for s in side),
            "d_power": median(s.noise**2 for s in side),
            "margin_percent": min(s.margin for s in side),
        }

    before, after = (metrics(side) for side in zip(*result.pairs, strict=True))
    deltas = {k: float(after[k] - v) for k, v in before.items()}
    if not all(isfinite(v) for v in deltas.values()):
        raise ValueError("Écart non fini.")
    return result.count, deltas
