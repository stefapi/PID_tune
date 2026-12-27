"""V7 versus V9 on identical Acro windows, with independent profile checks."""

import argparse
import csv
import sys
from contextlib import closing

import numpy as np
from hybrid import (
    acro_forecast,
    anchored,
    choose,
    forecast,
    gestures,
    improvement,
    training_loops,
)
from propulsion import FIELDS
from robust import ensemble
from study_closed_loop import ROOT
from study_coupled import get_windows
from study_robust import check, compare, selection_data
from study_robust import study as benchmark
from study_uncertainty import prepare_record

from pid_tune.analysis import chirp
from pid_tune.analysis.explorer import Traces
from pid_tune.blackbox.settings import AXES
from pid_tune.importer import Library

MODES = ("v7", "acro", "v9")


def evaluate(record, models, frozen, loops):
    row = check(record, models, frozen, MODES)
    held = gestures(record, 4)
    for key, scale in zip(MODES, frozen[1:], strict=True):
        if np.any(scale != 1):
            band = forecast(loops, scale)
            acro = acro_forecast(loops, scale, held, band)
            row[key + "_spectral_test"] = acro.worst
            row[key + "_joint_pass"] = int(row[key + "_pass"] and acro.worst >= 0.1)
    return row


def experiment(record, models, pid, loops):
    row, scales, scores = selection_data(record, models, pid)
    if scores is None:
        return row, None
    forecasts = [forecast(loops, scale) for scale in scales]
    signals = gestures(record, 3)
    acro = [
        acro_forecast(loops, s, signals, f)
        for s, f in zip(scales, forecasts, strict=True)
    ]
    choices = [scores.choose(), choose(scores, acro), choose(scores, forecasts, acro)]
    frozen = scales[[0, *choices]]
    row["different"] = int(choices[0] != choices[2])
    for key, j in zip(MODES, choices, strict=True):
        if j:
            row[key + "_validation"] = scores.gains()[:, j].min()
            row[key + "_spectral_min"] = acro[j].worst
            row[key + "_frequency"] = forecasts[j].consensus
            row[key + "_frequency_min"] = forecasts[j].worst
            row[key + "_votes"] = int((forecasts[j].gains >= 0.1).sum())
    row.update(evaluate(record, models, frozen, loops))
    return row, frozen


def study():
    fits = {}
    decisions = {}

    def run(record, models, pid):
        hz, loops = training_loops(record)
        fits[record.name, record.axis] = (hz, loops)
        row, frozen = experiment(record, models, pid, loops)
        if frozen is not None:
            decisions[record.name, record.axis] = frozen
        return row, frozen

    def profiles(name, target, axis, source, destination):
        row = compare(name, target, axis, source, destination)
        hz, loops = fits[name, axis]
        _, pid, freq, a = source
        _, other, _, b = destination
        band = (freq >= 5) & (freq <= 60)
        if not np.allclose(freq[band], hz):
            raise ValueError("incompatible frequencies")
        a, b = a[band], b[band]
        valid = np.isfinite(a) & np.isfinite(b) & (abs(b) > 1e-9)
        result = forecast(loops, other / pid)
        row["v9_valid"] = int(np.isfinite(result.gains).sum())
        row["measured_gain"] = improvement(a[valid], (b - a)[valid])
        i = result.center
        if i is not None:
            row["predicted_gain"] = improvement(
                loops[i].injection[valid], result.changes[i, valid]
            )
            delta = (b - a)[valid]
            norm = np.linalg.norm(delta)
            if norm > 1e-9:
                row["v9_delta"] = (
                    100 * np.linalg.norm(result.changes[i, valid] - delta) / norm
                )
        return row

    def replay(dst, models, frozen):
        return evaluate(dst, models, frozen, fits[dst.name, dst.axis][1])

    rows = list(benchmark(run=run, replay=replay, profiles_score=profiles))
    audit(rows, decisions, fits)
    yield from rows


def audit(rows, decisions, fits):
    """Counterfactual only. No measured flight used the newly chosen settings."""
    cache = ROOT / "build/closed-loop"
    sweeps = {}
    with closing(Library(cache)) as library:
        for row in rows:
            if row["status"] not in ("evaluated", "transfer"):
                continue
            name, axis = row["target"], row["axis"]
            prefix = (row["offset"],) if "offset" in row else ()
            frozen = decisions[(*prefix, row["source"], axis)]
            if name not in sweeps:
                session = library.import_file(ROOT / "data/blackbox/chirp" / name)[
                    "sessions"
                ][0]
                sweeps[name] = chirp.analyze_session(cache, session)
            q = [x for x in sweeps[name] if x.axis == axis and not x.reason]
            ref = chirp.combine(q)
            if ref is None or len(q) != 2:
                raise ValueError("sweeps")
            freq = ref.curve.frequency
            band = (freq >= 5) & (freq <= 60)
            hz, loops = fits[(*prefix, name, axis)]
            if not np.allclose(freq[band], hz):
                raise ValueError("reference grid")
            h = ref.curve.transfer[band]
            audit_loops = anchored(loops, h)
            row["reference_bins"] = int(np.isfinite(h).sum())
            for mode, scale in zip(MODES, frozen[1:], strict=True):
                if np.any(scale != 1):
                    gain = forecast(audit_loops, scale).worst
                    row[mode + "_anchored_min"] = gain
                    row[mode + "_audit_pass"] = int(
                        gain >= 0.1 and row[mode + "_joint_pass"]
                    )


def rotations():
    """Repeat the entire selection, including calibration, on each outer split."""
    rows = []

    def rotate(name, session, j, axis, pid, b, g):
        for offset in range(5):
            try:
                item = prepare_record(name, session, j, b, g - offset)
                physical = ensemble(item, session)
                hz, loops = training_loops(item)
                row, frozen = experiment(item, physical, pid, loops)
                if frozen is not None:
                    decisions[offset, name, axis] = frozen
                    fits[offset, name, axis] = (hz, loops)
            except ValueError as exc:
                row = {"source": name, "target": name, "axis": axis, "status": str(exc)}
            rows.append({"offset": offset, **row})

    cache = ROOT / "build/closed-loop"
    decisions = {}
    fits = {}
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            session = library.import_file(path)["sessions"][0]
            names = [f"{k}[{i}]" for i in range(3) for k in FIELDS] + [
                f"{k}[{i}]" for i in range(4) for k in ("motorPercent", "eRPM")
            ]
            data = Traces(cache / session["arrow"], session, [*names, "motorMargin"])
            for j, axis in enumerate(AXES):
                if not all(f"{k}[{j}]" in data.values for k in FIELDS):
                    continue
                pid = np.array(
                    [session["parameters"][axis + "PID"]["value"][k] for k in "PID"]
                )
                b, g = get_windows(data, j)
                rotate(path.name, session, j, axis, pid, b, g)
    audit(rows, decisions, fits)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rotations",
        action="store_true",
        help="repeat all five splits within each flight",
    )
    rows = rotations() if parser.parse_args().rotations else list(study())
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
