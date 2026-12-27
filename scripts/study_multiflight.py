"""Leave one complete flight out. CHIRPs are only used in the final scoring pass."""

import argparse
import csv
import sys
from contextlib import closing
from itertools import combinations

import numpy as np
from differential import spectra
from multiflight import (
    Flight,
    Profile,
    compatible,
    consensus_delta,
    controller,
    identify,
    observe,
    reclose,
)
from multiflight_search import select, trial, verify
from propulsion import FIELDS
from study_coupled import ROOT, get_windows

from pid_tune.analysis import chirp
from pid_tune.analysis.explorer import Traces
from pid_tune.blackbox.settings import AXES
from pid_tune.importer import Library


def load(*, channels=(), contacts=False):
    cache = ROOT / "build/closed-loop"
    flights = []
    sessions = {}
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            s = library.import_file(path)["sessions"][0]
            if not all(k in s["fields"] for k in channels):
                continue
            sessions[path.name] = s
            names = [f"{k}[{i}]" for i in range(3) for k in FIELDS] + [
                f"{k}[{i}]" for i in range(4) for k in ("motorPercent", "eRPM")
            ]
            data = Traces(cache / s["arrow"], s, [*names, "motorMargin", *channels])
            for j, axis in enumerate(AXES):
                if not all(f"{k}[{j}]" in data.values for k in FIELDS):
                    continue
                params = s["parameters"]
                pid = np.array([params[axis + "PID"]["value"][k] for k in "PID"])
                filters = tuple(
                    sorted(
                        (k, v["value"])
                        for k, v in params.items()
                        if k.startswith(
                            ("dterm_", "gyro_", "dyn_notch", "rpm_filter", "d_max")
                        )
                    )
                )
                profile = Profile(
                    path.name,
                    tuple(s[k] for k in ("craft", "board", "firmware")),
                    axis,
                    s["measured_hz"],
                    pid,
                    filters,
                )
                b, g = get_windows(data, j, channels=channels, contacts=contacts)
                flights.append(Flight(profile, b, g))
    return flights, sessions


def references(sessions):
    refs = {}
    for name, s in sessions.items():
        sweeps = chirp.analyze_session(ROOT / "build/closed-loop", s)
        for axis in AXES:
            q = [x for x in sweeps if x.axis == axis and not x.reason]
            ref = chirp.combine(q)
            if ref is None or len(q) != 2:
                continue
            f = ref.curve.frequency
            band = (f >= 5) & (f <= 60)
            refs[name, axis] = f[band], ref.curve.transfer[band]
    return refs


def score(target, train, loop, refs):
    p = target.profile
    freq, h = refs[p.name, p.axis]
    active = target.blocks[0].std(1) >= 5
    hz, fft = spectra(target.blocks[:, active], p.rate)
    if not np.allclose(freq, hz) or not np.allclose(train[0].hz, hz, rtol=0.0002):
        raise ValueError("grid")
    r, y, _, _, _, f = fft
    valid = np.isfinite(h)

    def error(pred, obs):
        return 100 * np.linalg.norm(pred - obs) / np.linalg.norm(obs)

    row = {
        "target": p.name,
        "axis": p.axis,
        "sources": " ".join(s.profile.name for s in train),
        "n": len(train),
        "train": sum(s.count for s in train),
        "test": int(active.sum()),
        "bins": int(valid.sum()),
        "chirp": error(loop.injection[valid], h[valid]),
        "acro": error(loop.injection * r + loop.gain * f, y),
    }
    for anchor in train:
        a = anchor.profile
        _, base = refs[a.name, p.axis]
        mask = valid & np.isfinite(base)
        initial = reclose(loop.injection, controller(loop, np.ones(3)), a.pid / p.pid)
        abstain = not np.isfinite(initial).all()
        delta = (loop.injection - initial)[mask]
        observed = (h - base)[mask]
        consensus = consensus_delta(train, p, a)
        yield {
            **row,
            "consensus_delta": error(consensus[mask], observed)
            if consensus is not None
            else 100.0,
            "consensus_abstain": int(consensus is None),
            "anchor": a.name,
            "changed": int(np.any(a.pid != p.pid)),
            "delta": error(delta, observed) if not abstain else 100.0,
            "abstain": int(abstain),
        }


def study(*, search=False):
    flights, sessions = load()
    plans = []
    evidence = {}
    for dst in flights:
        pool = [s for s in flights if compatible(s.profile, dst.profile)]
        if len(pool) < 2:
            continue
        for flight in pool:
            key = flight.profile.name, flight.profile.axis
            if key not in evidence:
                evidence[key] = observe(flight)
        if search:
            trials = {
                f.profile.name: trial(
                    f,
                    evidence[f.profile.name, f.profile.axis],
                    dst.profile,
                    sessions[f.profile.name],
                )
                for f in pool
            }
        for n in (1, len(pool)):
            for items in combinations(pool, n):
                train = [evidence[x.profile.name, x.profile.axis] for x in items]
                if search:
                    cases = [trials[f.profile.name] for f in items]
                    index, metrics = select(cases)
                    plans.append(
                        (
                            dst,
                            cases,
                            index,
                            dict(
                                target=dst.profile.name,
                                axis=dst.profile.axis,
                                sources=" ".join(f.profile.name for f in items),
                                n=n,
                                **metrics,
                            ),
                        )
                    )
                    continue
                loop = identify(train, dst.profile)
                plans.append((dst, train, loop))
    if search:
        for dst, cases, (index, diagnostic), row in plans:
            main = verify(cases, dst, index)
            probe = main if index == diagnostic else verify(cases, dst, diagnostic)
            yield {**row, **main, **{"pilot_" + k: v for k, v in probe.items()}}
        return
    refs = references(sessions)
    for dst, train, loop in plans:
        yield from score(dst, train, loop, refs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--search",
        action="store_true",
        help="compare robust PID decisions on whole held-out flights",
    )
    rows = list(study(search=parser.parse_args().search))
    w = csv.DictWriter(
        sys.stdout,
        fieldnames=list(dict.fromkeys(k for row in rows for k in row)),
        lineterminator="\n",
    )
    w.writeheader()
    for row in rows:
        w.writerow(
            {
                k: round(float(v), 6) if isinstance(v, float) else v
                for k, v in row.items()
            }
        )
