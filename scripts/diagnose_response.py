"""Audit tracking refusals on unfiltered Acro intervals. Diagnostic probes only."""

import argparse
import csv
import sys
from contextlib import closing
from pathlib import Path

import numpy as np

from pid_tune.analysis.explorer import Traces
from pid_tune.analysis.maneuvers import influence
from pid_tune.analysis.navigation import Selection
from pid_tune.analysis.response import (
    MIN_BAND_HZ,
    RELATIVE_FLOOR,
    estimate_transfer,
    wiener,
)
from pid_tune.analysis.tracking import tracking
from pid_tune.importer import Library

ROOT = Path(__file__).resolve().parents[1]


def probe(x, y):
    # Same windows as Welch. Coherence alone is an optimistic diagnostic,
    # never a substitute for the repeatability and excitation checks.
    taper = np.hanning(x.shape[1])
    a, b = (np.fft.rfft(v * taper) for v in (x, y))
    xx = abs(a) ** 2
    power = xx.mean(0)
    _, coh = estimate_transfer(power, (abs(b) ** 2).mean(0), (a.conj() * b).mean(0))
    power[1:-1] *= 2
    return power, coh, xx


def gap(mask):
    return int(np.flatnonzero(np.r_[~mask, True])[0])


def audit(t, axis, r):
    s = r.spectrum
    result = {
        "windows": len(s.starts),
        "clock": s.rejected_clock,
        "wiener": r.refusal or "ok",
        "welch": int(s.accepted.sum()),
    }
    if not len(s.starts):
        return result
    idx = s.starts[:, None] + np.arange(s.size)
    x, y = (
        t.values[f"{name}[{axis}]"][idx].astype(float)
        for name in ("setpoint", "gyroADC")
    )
    f = s.frequency
    band = (f > 0) & (f <= MIN_BAND_HZ)

    def edge(mask):
        i = gap(mask)
        return round(float(f[i - 1]), 2) if i else None

    i = gap(s.accepted)
    _, coh, _ = probe(x, y)
    centered, cc, energy = probe(
        x - x.mean(1, keepdims=True), y - y.mean(1, keepdims=True)
    )
    # Select by input alone, never by observed gyro agreement.
    activity = energy[:, (f >= 5) & (f <= 30)].sum(1)
    count = max(1, len(x) // 4)
    ranked = np.argsort(activity)
    active = ranked[-count:]
    quiet = ranked[:count]
    control = np.linspace(0, len(x) - 1, count, dtype=int)
    _, uc, _ = probe(x[control], y[control])
    _, ac, _ = probe(x[active], y[active])
    _, qc, _ = probe(x[quiet], y[quiet])
    relative = (
        s.input_psd / s.input_psd.max() if s.input_psd.max() > 0 else np.zeros_like(f)
    )
    nearest = int(np.argmin(abs(f - MIN_BAND_HZ)))
    # Best case: exact cross-spectrum for a pure delay, no disturbances.
    if s.input_psd.max() > 0:
        delay = round(0.003 * s.rate)
        exact = s.input_psd * np.exp(-2j * np.pi * f * delay / s.rate)
        horizon = round(0.1 * s.rate) + 1
        simulated = wiener(s.input_psd, exact)[:horizon]
        stronger = wiener(s.input_psd, exact, 10 * RELATIVE_FLOOR)[:horizon]
        result.update(
            delay_tail=round(float(np.median(simulated[-(len(simulated) // 4) :])), 4),
            delay_max=round(float(simulated.max()), 4),
            delay_pre=round(float(simulated[delay - 1]), 4) if delay else None,
            delay_delta=round(float(np.max(abs(simulated - stronger))), 4),
        )
    result.update(
        first=s.reasons[i] if i < len(f) else "",
        continuous=edge(s.accepted),
        bins=int(band.sum()),
        accepted=int(s.accepted[band].sum()),
        weak_input=int((s.reasons[band] == "weak_input").sum()),
        low_coherence=int((s.reasons[band] == "low_coherence").sum()),
        unstable=int((s.reasons[band] == "unstable").sum()),
        power_only=edge(relative >= RELATIVE_FLOOR),
        coherence_only=edge(coh >= 0.8),
        coherent=int((coh[band] >= 0.8).sum()),
        centered_coherent=int((cc[band] >= 0.8).sum()),
        centered_both=int(
            (
                (cc[band] >= 0.8) & (centered[band] >= RELATIVE_FLOOR * centered.max())
            ).sum()
        ),
        both=int(((coh[band] >= 0.8) & (relative[band] >= RELATIVE_FLOOR)).sum()),
        uniform_coherent=int((uc[band] >= 0.8).sum()),
        active_coherent=int((ac[band] >= 0.8).sum()),
        quiet_coherent=int((qc[band] >= 0.8).sum()),
        active_edge=edge(ac >= 0.8),
        active80=round(float(ac[nearest]), 4),
        coherence80=round(float(coh[nearest]), 4),
        relative80_db=round(float(10 * np.log10(max(relative[nearest], 1e-30))), 2),
    )
    return result


def review(axis):
    if not axis.response:
        yield {"status": ",".join(axis.blockers) or "no_rate"}
        return
    for kind in ("attack", "stop", "reverse"):
        events = [e for e in axis.maneuvers if e.kind == kind]
        v = influence(events, axis.response.spectrum)
        yield {
            "status": "ok" if events else "no_candidate",
            "kind": kind,
            "events": len(events),
            "groups": len({e.group for e in events}),
            "rail_contact": sum(e.margin is not None and e.margin <= 0 for e in events),
            "margin_unknown": sum(e.margin is None for e in events),
            "secondary_over20": sum(
                any(p > 20 for _, p in e.secondary) for e in events
            ),
            "gas_under30": sum(e.gas_band == 0 for e in events),
            "spectral_groups": len(v.groups) if v else 0,
            "retained": int(v.accepted.sum()) if v else None,
            "welch_retained": int(v.historical.sum()) if v else None,
            "intersection": int((v.accepted & v.historical).sum()) if v else None,
            "dominant_rejections": int((v.reasons == "dominant").sum()) if v else None,
            "delay_bins": int(np.isfinite(v.delay_ms).sum()) if v else None,
        }


def rows(cache, paths, maneuvers=False):
    with closing(Library(cache)) as library:
        for path in paths:
            record = library.import_file(path)
            for s in record["sessions"]:
                if s["status"] == "error":
                    raise RuntimeError(s.get("error"))
                if not s.get("arrow") or not s.get("frames"):
                    continue
                s.update(file=path.name, sha256=record["sha256"])
                t = Traces(
                    cache / s["arrow"],
                    s,
                    [
                        f"{name}[{i}]"
                        for i in range(3)
                        for name in ("setpoint", "gyroADC")
                    ],
                )
                ref = Selection(
                    int(t.x[0]),
                    int(t.x[-1]) + 1,
                    (),
                    0,
                    "PID tracking",
                    ("gyroADC[0]",),
                ).encode(t)
                for i, a in enumerate(tracking(cache, s, ref).axes):
                    if maneuvers:
                        for item in review(a):
                            yield {
                                "file": path.name,
                                "session": s["index"],
                                "axis": a.axis,
                                **item,
                            }
                        continue
                    diag = (
                        audit(t, i, a.response)
                        if a.response
                        else {"wiener": ",".join(a.blockers) or "no_rate"}
                    )
                    yield {
                        "file": path.name,
                        "session": s["index"],
                        "axis": a.axis,
                        **diag,
                    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT / "build" / "response-audit")
    parser.add_argument(
        "--maneuvers",
        action="store_true",
        help="Report candidate groups and spectral influence per axis and family",
    )
    parser.add_argument("files", type=Path, nargs="*")
    args = parser.parse_args()
    data = list(
        rows(
            args.cache,
            args.files
            or [
                *sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")),
                ROOT / "data/blackbox/good_tune.bbl",
                ROOT / "data/blackbox/stock_tune.bfl",
            ],
            args.maneuvers,
        )
    )
    writer = csv.DictWriter(
        sys.stdout,
        lineterminator="\n",
        fieldnames=list(dict.fromkeys(k for row in data for k in row)),
    )
    writer.writeheader()
    writer.writerows(data)
