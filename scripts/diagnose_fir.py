"""T28 offline audit. All reported estimates are raw, including refused metrics."""

import csv
import sys
from contextlib import closing
from pathlib import Path

import numpy as np

from pid_tune.analysis.explorer import Traces
from pid_tune.analysis.identification import (
    METRICS,
    PROFILE,
    Segment,
    benchmark,
    partition,
)
from pid_tune.analysis.navigation import Selection
from pid_tune.analysis.response import step_metrics
from pid_tune.analysis.tracking import tracking
from pid_tune.importer import Library

ROOT = Path(__file__).resolve().parents[1]


def systems(rate):
    delay = round(0.003 * rate)
    t = np.maximum(0, (np.arange(round(0.1 * rate) + 1) - delay) / rate)
    yield "delay", np.eye(1, len(t), delay)[0]
    for damping in (0.45, 1.0):
        w = 2 * np.pi * 30
        if damping == 1:
            step = 1 - (1 + w * t) * np.exp(-w * t)
        else:
            q = np.sqrt(1 - damping**2)
            step = 1 - np.exp(-w * damping * t) * (
                np.cos(w * q * t) + damping / q * np.sin(w * q * t)
            )
        yield "damped" if damping < 1 else "critical", np.diff(step, prepend=0.0)


def simulate(segments, h, scenario, rate):
    rng = np.random.default_rng(42)
    out = []
    for s in segments:
        y = np.convolve(s.x, h)[: len(s.x)]
        if scenario == "noise":
            y += rng.normal(0, 5, len(y))
        if scenario == "clip":
            y = np.clip(y, -120, 120)
        mid = len(y) // 2
        pieces = (
            [(0, mid), (mid + round(0.01 * rate), len(y))]
            if scenario == "gap"
            else [(0, len(y))]
        )
        for a, b in pieces:
            out.append(Segment(s.group, s.first + a, s.x[a:b], y[a:b]))
    return out


def evaluate(segments, rate, system, scenario, truth):
    results = benchmark(segments, rate)
    usable = [s for s in segments if len(s.x) > round(0.1 * rate)]
    for method in ("fir", "wiener"):
        row = {
            "profile": PROFILE,
            "system": system,
            "scenario": scenario,
            "method": method,
            **{
                role: len({s.group for s in usable if s.role == role})
                for role in ("fit", "validation", "test")
            },
            "discarded": len(segments) - len(usable),
        }
        result = results.get(method)
        if result:
            row.update(
                rank=result.rank,
                support_hz=result.support_hz,
                taps=len(result.model.impulse),
                penalty=result.model.penalty,
                negative_energy=result.model.negative_fraction,
                validation_rmse=result.validation,
                test_rmse=result.test.rmse,
                test_sd=result.test.spread,
                baseline_rmse=result.baseline,
                delay_samples=result.delay_samples,
                delayed_rmse=result.delayed_rmse,
                residual_corr=result.test.correlation,
                plateau=result.step.plateau if result.step else None,
            )
        for i, k in enumerate(METRICS):
            value = getattr(result.step, k) if result and result.step else None
            expected = getattr(truth, k) if truth else None
            row[k] = value
            row[k + "_bias"] = (
                value - expected if value is not None and expected is not None else None
            )
            row[k + "_spread"] = result.sensitivity[i] if result else None
            row[k + "_refusal"] = (
                result.reasons[i]
                if result
                else (
                    "partition"
                    if min(row[r] for r in ("fit", "validation", "test")) == 0
                    else "rank"
                    if method == "fir"
                    else "spectrum"
                )
            )
        yield {k: round(v, 6) if isinstance(v, float) else v for k, v in row.items()}


def rows(cache):
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            record = library.import_file(path)
            for s in record["sessions"]:
                s.update(file=path.name, sha256=record["sha256"])
                t = Traces(cache / s["arrow"], s, ["gyroADC[0]"])
                ref = Selection(
                    int(t.x[0]),
                    int(t.x[-1]) + 1,
                    (),
                    0,
                    "PID tracking",
                    ("gyroADC[0]",),
                ).encode(t)
                axes = tracking(cache, s, ref).axes
                rate = s["measured_hz"]
                for axis, segments in zip(axes, partition(axes, rate), strict=True):
                    meta = {
                        "file": path.name,
                        "session": s["index"],
                        "axis": axis.axis,
                        "rate": rate,
                        "events": len(axis.maneuvers),
                        "clock_rejected": sum(
                            m.x is None
                            for m in axis.maneuvers
                            if len(m.target) == axis.response.spectrum.size // 2
                        ),
                        "groups": "|".join(
                            f"{v.group}@{v.first}-{v.first + len(v.x)}"
                            for v in segments
                        ),
                    }
                    for name, h in systems(rate):
                        truth = step_metrics(np.cumsum(h), rate)
                        for case in ("clean", "noise", "clip", "gap"):
                            simulated = simulate(segments, h, case, rate)
                            for result in evaluate(simulated, rate, name, case, truth):
                                yield {**meta, **result}
                    for result in evaluate(segments, rate, "gyro", "flight", None):
                        yield {**meta, **result}


if __name__ == "__main__":
    data = list(rows(ROOT / "build/response-audit"))
    writer = csv.DictWriter(
        sys.stdout,
        fieldnames=list(dict.fromkeys(k for row in data for k in row)),
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(data)
