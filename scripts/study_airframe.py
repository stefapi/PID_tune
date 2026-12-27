"""Reproduce the isolated acceleration and downstream tests for the fourth model."""

import csv
import sys
from contextlib import closing

import numpy as np
from airframe import Body, estimate, spectrum
from propulsion import FIELDS, identify, windows
from study_closed_loop import AOS, ROOT, reference
from study_propulsion import compare, evaluate

from pid_tune.analysis import chirp
from pid_tune.analysis.explorer import Traces
from pid_tune.blackbox.settings import AXES
from pid_tune.importer import Library


def candidates(train, s, axis):
    base = identify(train, s, axis)
    variants = {"v3": Body.baseline(base)}
    labels = ["damped", "individual", "linear"]
    if axis == "yaw":
        labels.append("reaction")
    for label in labels:
        try:
            variants[label] = estimate(
                base,
                train,
                axis,
                asymmetric=label == "individual",
                linear=label == "linear",
                damping=label != "reaction",
            )
        except ValueError as exc:
            print(axis, label, exc, file=sys.stderr)
    return variants


def cross_validate(blocks, groups, s, axis):
    # Each active window is tested once, no fit on adjacent overlapping frames.
    errors = {}
    for fold in range(5):
        active = np.std(blocks[0], axis=1) >= 5
        test = blocks[:, (groups % 5 == fold) & active]
        if test.shape[1] == 0:
            continue
        train = blocks[:, groups % 5 != fold]
        try:
            models = candidates(train, s, axis)
            reserved = spectrum(test, s["measured_hz"])
            for name, body in models.items():
                errors.setdefault(name, {})[fold] = body.loss(reserved)
        except ValueError as exc:
            print(axis, fold, exc, file=sys.stderr)
    return errors


def fit(data, axis, *, transfer=False):
    s = data.session
    blocks, groups = windows(data, AXES.index(axis))
    train = blocks[:, groups % 5 < 3]
    active = np.std(blocks[0], axis=1) >= 5
    validation = blocks[:, (groups % 5 == 3) & active]
    test = blocks[:, (groups % 5 == 4) & active]
    rate = s["measured_hz"]
    variants = candidates(train, s, axis)
    if transfer:
        # The source provides all coefficients. Only rotor spectra and measured
        # acceleration from the second flight enter the prediction and its score.
        observed = spectrum(blocks[:, active], rate)
        for label, body in variants.items():
            yield {
                "body": body,
                "variant": label,
                "active_spectrum": observed,
                "freq": np.fft.rfftfreq(blocks.shape[-1], 1 / rate),
            }
        return
    if not test.shape[1]:
        raise ValueError("no test gestures")
    pid = [s["parameters"][axis + "PID"]["value"][k] for k in "PID"]
    valid = spectrum(validation, rate)
    selected = (
        min(variants, key=lambda k: variants[k].loss(valid))
        if validation.shape[1] >= 3
        else "v3"
    )
    reserved = spectrum(test, rate)
    training = spectrum(train, rate)
    cv = cross_validate(blocks, groups, s, axis)
    for name, body in variants.items():
        m = body.model
        rmse, _, clip, _, _ = evaluate(m, test, [(1, 1, 1)])
        folds = cv.get(name, {})
        cv_error = (
            round(100 * np.sqrt(np.mean(list(folds.values()))), 3) if folds else ""
        )
        wins = sum(v < cv["v3"][k] - 1e-10 for k, v in folds.items())
        # Diagnostic only. Negative lags never enter the causal models.
        undelayed = body.predict(training) * training.q ** (-m.delay)
        cross = np.sum(undelayed.conj() * training.acceleration, axis=0)
        limit = round(0.006 * m.rate)
        best_delay = max(
            range(-limit, limit + 1),
            key=lambda k: (cross * training.q ** (-k)).real.sum(),
        )
        metrics = {
            "folds": len(folds),
            "wins": wins,
            "cv_error": cv_error,
            "reaction": round(body.reaction, 4),
            "rotor_weights": " ".join(f"{w:.6g}" for w in body.weights),
            "lag_diagnostic_ms": round(1000 * best_delay / m.rate, 2),
            "selected": int(selected == name),
            "drag": m.damping,
            "validation_error": round(100 * np.sqrt(body.loss(valid)), 3)
            if validation.shape[1]
            else "",
            "accel_error": round(100 * np.sqrt(body.loss(reserved)), 3),
            "test_rmse": round(rmse[0], 3),
            "clip_pct": round(100 * clip[0], 3),
        }
        yield {
            "body": body,
            "model": m,
            "variant": name,
            "axis": axis,
            "pid": pid,
            "freq": np.fft.rfftfreq(blocks.shape[-1], 1 / m.rate),
            "train": train.shape[1],
            "validation": validation.shape[1],
            "test": test.shape[1],
            "replay": metrics,
        }


def study(*, transfer=False):
    cache = ROOT / "build/closed-loop"
    records = {}
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            s = library.import_file(path)["sessions"][0]
            names = [f"{k}[{i}]" for i in range(3) for k in FIELDS] + [
                f"{k}[{i}]" for i in range(4) for k in ("motorPercent", "eRPM")
            ]
            data = Traces(cache / s["arrow"], s, [*names, "motorMargin"])
            fits = {}
            for axis in AXES:
                try:
                    fits[axis] = list(fit(data, axis, transfer=transfer))
                except ValueError as exc:
                    print(path.name, axis, exc, file=sys.stderr)
            sweeps = () if transfer else chirp.analyze_session(cache, s)
            for axis, items in fits.items():
                samples = (
                    None
                    if transfer
                    else np.stack(
                        [data.values[f"{k}[{AXES.index(axis)}]"] for k in FIELDS]
                    ).astype(float)
                )
                ref = (
                    None
                    if transfer
                    else reference(
                        [q for q in sweeps if q.axis == axis and not q.reason], samples
                    )
                )
                for a in items:
                    a.update(
                        name=path.name,
                        ref=ref,
                        identity=tuple(
                            s.get(k) for k in ("craft", "board", "firmware")
                        ),
                    )
                    records[path.name, axis, a["variant"]] = a
    for (name, axis, variant), a in records.items():
        if transfer:
            for (target, other, kind), b in records.items():
                if (
                    target == name
                    or other != axis
                    or kind != "v3"
                    or not all(a["identity"])
                    or a["identity"] != b["identity"]
                ):
                    continue
                if not np.allclose(a["freq"], b["freq"], rtol=0.0002):
                    raise ValueError("incompatible cadence")
                observed = b["active_spectrum"]
                yield {
                    "source": name,
                    "target": target,
                    "axis": axis,
                    "variant": variant,
                    "windows": observed.acceleration.shape[0],
                    "accel_error": round(100 * np.sqrt(a["body"].loss(observed)), 3),
                }
            continue
        targets = [name]
        if name in AOS and axis != "yaw":
            targets.extend(t for t in AOS if t != name)
        for t in targets:
            yield compare(a, records[t, axis, "v3"])


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--transfer",
        action="store_true",
        help="Test acceleration across flights without using sweeps",
    )
    rows = list(study(transfer=parser.parse_args().transfer))
    if not rows:
        parser.error("No comparable flights")
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
