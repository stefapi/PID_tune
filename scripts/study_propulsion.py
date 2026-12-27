"""Third-generation bench. Fit and replay Acro first, then unseal CHIRP references."""

import csv
import sys
from contextlib import closing

import numpy as np
from propulsion import FIELDS, identify, replay, windows
from study_closed_loop import AOS, ROOT, delta_score, error, reference

from pid_tune.analysis import chirp
from pid_tune.analysis.explorer import Traces
from pid_tune.blackbox.settings import AXES
from pid_tune.importer import Library


def compare(a, b):
    f = a["freq"]
    if not np.allclose(f, b["freq"], rtol=0.0002):
        raise ValueError("grid")
    band = (f >= 5) & (f <= 60)
    baseline = a["model"].transfer(f[band])[1]
    scale = np.array(b["pid"]) / a["pid"]
    g, h = a["model"].transfer(f[band], scale)
    target, plant = (x[band] for x in b["ref"])
    initial = a["ref"][0][band]
    paired = np.isfinite(target) & (abs(target) > 1e-9)
    common = np.isfinite(plant) & (abs(plant) > 1e-9)
    model = a["model"]
    return {
        "source": a["name"],
        "target": b["name"],
        "axis": a["axis"],
        "variant": a["variant"],
        "train": a["train"],
        "validation": a["validation"],
        "test": a["test"],
        "mix_fit": round(model.mixer_fit, 4),
        "rotor_fit": round(model.rotor_fit, 4),
        "body_fit": round(model.body_fit, 4),
        "tau_ms": round(model.tau * 1000),
        "delay_ms": round(model.delay / model.rate * 1000, 2),
        "gain": round(model.mix * model.rotor * model.acceleration, 2),
        "base_radius": round(model.radius(), 7),
        "target_radius": round(model.radius(scale), 7),
        **a["replay"],
        "tracking_bins": int(paired.sum()),
        "plant_bins": int(common.sum()),
        "identified_pct": error(g, plant, common),
        "baseline_pct": error(baseline, target, paired),
        "simulation_pct": error(h, target, paired),
        "delta_bins": int((paired & np.isfinite(initial)).sum()),
        "delta_error_pct": delta_score(initial, target, baseline, h, paired),
    }


def rms(x):
    return np.sqrt(np.mean(x**2, axis=(-1, -2)))


def evaluate(model, blocks, scales):
    out, clipped, d = replay(model, blocks, scales)
    # Omit the first 100 ms of each independent initialization.
    tail = slice(round(model.rate * 0.1), None)
    r, y = blocks[:2, :, tail]
    simulated = out[:, :, tail]
    return (
        rms(simulated - y),
        rms(simulated - r),
        clipped[:, :, tail].mean(axis=(1, 2)),
        rms(d[:, :, tail]),
        float(rms(y - r)),
    )


def screening(models, validation, test, pid):
    # Test each neighbouring integer separately. Do not output candidate settings.
    scales = np.vstack([np.ones(3), 1 + np.eye(3) / pid, 1 - np.eye(3) / pid])
    passed = np.ones(len(scales), bool)
    worst = np.full(len(scales), -np.inf)
    for model in models:
        _, tracking, clip, d, _ = evaluate(model, validation, scales)
        passed &= (tracking < tracking[0]) & (clip <= clip[0]) & (d <= d[0])
        passed &= np.array([model.radius(s) < 1 for s in scales])
        worst = np.maximum(worst, tracking / max(tracking[0], 1e-12))
    if any(m.radius() >= 1 for m in models) or not passed.any():
        return 0, "", ""
    winner = np.argmin(np.where(passed, worst, np.inf))
    confirmed = ""
    if test.shape[1] >= 3:
        confirmed = True
        for model in models:
            _, tracking, clip, d, _ = evaluate(model, test, scales[[0, winner]])
            confirmed = confirmed and bool(
                tracking[1] < tracking[0] and clip[1] <= clip[0] and d[1] <= d[0]
            )
    return int(passed.sum()), round(100 * (1 - worst[winner]), 3), confirmed


def grouped(blocks, train):
    """Dominant active regime from training only, by throttle proxy and intensity."""
    gas = blocks[6:10].mean((0, 2))
    amplitude = np.std(blocks[0], axis=1)
    labels = np.digitize(gas, [20, 40, 60]) * 3 + np.digitize(amplitude, [5, 50])
    active = train & (amplitude >= 5)
    if not active.any():
        raise ValueError("no active regime")
    return active & (labels == np.bincount(labels[active]).argmax())


def delay_baseline(blocks, train, rate):
    # Choose the delay on training windows only.
    start = round(0.1 * rate)
    r, y = blocks[:2, train]
    return min(
        range(round(0.05 * rate) + 1),
        key=lambda d: rms(r[:, start - d : r.shape[1] - d] - y[:, start:]),
    )


def fit(data, axis):
    s = data.session
    pid = [s["parameters"][axis + "PID"]["value"][k] for k in "PID"]
    blocks, groups = windows(data, AXES.index(axis))
    if any(type(x) is not int or x <= 0 for x in pid):
        raise ValueError("inactive gain")
    # Rotate whole 2 s groups, keeping the validation and test gestures out of fitting.
    train = groups % 5 < 3
    active = np.std(blocks[0], axis=1) >= 5
    validation = blocks[:, (groups % 5 == 3) & active]
    test = blocks[:, (groups % 5 == 4) & active]
    models = {}
    if not train.any():
        raise ValueError("no training data")
    delay = delay_baseline(blocks, train, s["measured_hz"])
    masks = {}
    for variant in ("physical", "instrumental", "regime"):
        try:
            masks[variant] = grouped(blocks, train) if variant == "regime" else train
            models[variant] = identify(
                blocks[:, masks[variant]],
                s,
                axis,
                instrumental=variant == "instrumental",
            )
        except ValueError as exc:
            print(s.get("craft"), axis, variant, exc, file=sys.stderr)
    ensemble = list(models.values())
    dynamic = s["parameters"].get("dterm_lpf1_dyn_hz", {}).get("value") or {}
    if "physical" in models and dynamic.get("min"):
        for endpoint in ("min", "max"):
            ensemble.append(identify(blocks[:, train], s, axis, endpoint=endpoint))
    count, best, repeated = (
        screening(ensemble, validation, test, pid)
        if len(models) == 3 and validation.shape[1] >= 3
        else (None, "", "")
    )
    for variant, model in models.items():
        metrics = {
            "test_rmse": "",
            "delay_rmse": "",
            "lag_samples": delay,
            "setpoint_rmse": "",
            "clip_pct": "",
            "screened": count,
            "best_gain_pct": best,
            "simulated_repeat": repeated,
        }
        if test.shape[1]:
            rmse, _, clip, _, naive = evaluate(model, test, [(1, 1, 1)])
            start = round(0.1 * model.rate)
            metrics.update(
                delay_rmse=round(
                    float(
                        rms(
                            test[0, :, start - delay : test.shape[2] - delay]
                            - test[1, :, start:]
                        )
                    ),
                    3,
                ),
                test_rmse=round(rmse[0], 3),
                setpoint_rmse=round(naive, 3),
                clip_pct=round(clip[0] * 100, 3),
            )
        yield {
            "model": model,
            "variant": variant,
            "axis": axis,
            "pid": pid,
            "freq": np.fft.rfftfreq(blocks.shape[-1], 1 / model.rate),
            "train": int(masks[variant].sum()),
            "validation": validation.shape[1],
            "test": test.shape[1],
            "replay": metrics,
        }


def study():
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
                    fits[axis] = list(fit(data, axis))
                except ValueError as exc:
                    print(path.name, axis, exc, file=sys.stderr)
            sweeps = chirp.analyze_session(cache, s)
            for axis, items in fits.items():
                if not items:
                    continue
                samples = np.stack(
                    [data.values[f"{k}[{AXES.index(axis)}]"] for k in FIELDS]
                ).astype(float)
                ref = reference(
                    [q for q in sweeps if q.axis == axis and not q.reason], samples
                )
                for a in items:
                    a.update(name=path.name, ref=ref)
                    records[path.name, axis, a["variant"]] = a
    for (name, axis, variant), a in records.items():
        targets = [name]
        if name in AOS and axis != "yaw":
            targets.extend(t for t in AOS if t != name)
        for t in targets:
            if (t, axis, variant) in records:
                yield compare(a, records[t, axis, variant])


if __name__ == "__main__":
    rows = list(study())
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
