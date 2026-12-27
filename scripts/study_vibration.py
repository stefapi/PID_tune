"""V34. Disturbance diagnostics and held-out verification of Pareto choices."""

import csv
from contextlib import closing

import numpy as np
from pareto import front
from regimes import train
from study_coupled import mixer
from study_physical import read
from study_quad import AXES, ROOT, load
from study_wideband import trials
from vibration import identify, power_pair, replay, vibration_cost
from wideband import Filters

from pid_tune.importer import Library

FILES = (
    "vibration_rotors",
    "vibration_notches",
    "vibration_front",
    "vibration_validation",
)


def natural(f, mask):
    hz, (base, pred, control) = identify(f, mixer(f.b[:, mask]), mask)
    for j, axis in enumerate(AXES):
        for lo, hi in ((5, 60), (60, 100), (100, 200), (200, 300), (300, 600)):
            use = (hz > lo) & (hz <= hi)
            den = base[j, use].sum()
            yield {
                "flight": f.name,
                "axis": axis,
                "low": lo,
                "high": hi,
                "bins": use.sum(),
                "skill": 100 * (1 - pred[j, use].sum() / den),
                "shifted": 100 * (1 - control[j, use].sum() / den),
                "wins": (
                    (pred[j, use] < base[j, use]) & (pred[j, use] < control[j, use])
                ).sum(),
            }


def notches(f, hz, frames, tracks):
    centers = np.stack(tracks)
    for j, axis in enumerate(AXES):
        for lo, hi in ((60, 300), (300, 600)):
            band = (hz > lo) & (hz <= hi)
            raw, rpm, dyn, actual, rpm_control, dyn_control = [
                a[j, ..., band] for a in frames
            ]
            norm = np.linalg.norm(actual)
            active = centers[:, j]
            yield {
                "flight": f.name,
                "axis": axis,
                "low": lo,
                "high": hi,
                "active": np.mean(active > 0),
                "center_hz": np.median(active[active > 0]) if np.any(active) else "",
                "raw": 100 * np.linalg.norm(raw - actual) / norm,
                "rpm": 100 * np.linalg.norm(rpm - actual) / norm,
                "combined": 100 * np.linalg.norm(dyn - actual) / norm,
                "shifted_rpm": 100 * np.linalg.norm(rpm_control - actual) / norm,
                "shifted_dynamic": 100 * np.linalg.norm(dyn_control - actual) / norm,
                "observed_db": 20 * np.log10(norm / np.linalg.norm(raw)),
                "estimated_db": 20
                * np.log10(np.linalg.norm(dyn) / np.linalg.norm(raw)),
            }


def choices(values, allowed):
    keep = front(values, allowed)
    indices = np.flatnonzero(keep)
    if not len(indices):
        raise ValueError("no feasible reference")
    subset = values[indices]
    spread = np.ptp(subset, axis=0)
    normalized = (subset - subset.min(0)) / np.where(spread > 0, spread, 1)
    picks = {}
    for label, metric in zip(
        ("tracking", "quiet", "robust", "balanced"),
        [*subset.T, -np.linalg.norm(1 - normalized, axis=1)],
        strict=True,
    ):
        index = indices[metric.argmax()]
        picks.setdefault(index, []).append(label)
    return keep, picks


def rank(f, rows, current, power):
    filters = {s.cutoffs: s for s in current.grid()}
    summary = []
    for r in rows:
        pid = np.array(r["pid"].split(), int).reshape(3, 3)
        new = filters[int(r["gyro_hz"]), int(r["d_hz"])]
        effort = vibration_cost(power, f.pid, pid, current, new)
        cost = max(float(r["noise_mean"]), *effort.mean(1))
        summary.append(
            {
                "flight": f.name,
                "pid": r["pid"],
                "gyro_hz": new.gyro.cutoff,
                "d_hz": new.d.cutoff,
                "tracking": float(r["worst"]),
                "replay": float(r["noise_mean"]),
                "estimated": effort[0].mean(),
                "observed": effort[1].mean(),
                "noise": cost,
                "axis_max": effort.max(),
                "peak": float(r["peak"]),
                "v33": int(r["eligible"]),
            }
        )
    objectives = np.array([[r["tracking"], -r["noise"], -r["peak"]] for r in summary])
    allowed = np.array(
        [
            float(r["effort"]) <= 5
            and float(r["peak"]) <= 2
            and float(r["yaw"]) >= -0.1
            for r in rows
        ]
    )
    keep, picks = choices(objectives, allowed)
    return [
        {**r, "preference": " ".join(picks.get(i, []))}
        for i, r in enumerate(summary)
        if keep[i]
    ]


def validate(f, b, bank, current, choice, power):
    pid = np.array(choice["pid"].split(), int).reshape(3, 3)
    new = next(
        s for s in current.grid() if s.cutoffs == (choice["gyro_hz"], choice["d_hz"])
    )
    _, _, score = next(trials(f, b, bank, current, (new, pid)))
    effort = vibration_cost(power, f.pid, pid, current, new)
    worst = max(score["noise_mean"], *effort.mean(1))
    stable = (
        score["eligible"]
        and choice["v33"]
        and effort.max() <= 1e-8
        and choice["axis_max"] <= 1e-8
    )
    unchanged = np.array_equal(f.pid, pid) and current == new
    return {
        **choice,
        "test_tracking": score["worst"],
        "test_noise": worst,
        "test_peak": score["peak"],
        "test_estimated": effort[0].mean(),
        "test_observed": effort[1].mean(),
        "test_axis_max": effort.max(),
        "test_motor_replay": score["noise"],
        "test_band_min": min(score[k] for k in ("low", "middle", "high")),
        "passes": score["eligible"],
        "confidence": "reference" if unchanged else "provisional" if stable else "low",
    }


def study():
    archive = read("wideband_search")
    rotors, stages, frontier, checks = [], [], [], []
    with closing(Library(ROOT / "build/closed-loop")) as library:
        for f in load(battery=True, unfiltered=True):
            session = library.import_file(ROOT / "data/blackbox/chirp" / f.name)[
                "sessions"
            ][0]
            current = Filters.read(session)
            mask = f.groups % 5 < 3
            hz, frames, _ = replay(f, f.b[:, mask])
            candidates = rank(
                f,
                [r for r in archive if r["flight"] == f.name],
                current,
                power_pair(hz, frames),
            )
            frontier.extend(candidates)
            rotors.extend(natural(f, mask))
            b = f.b[:, ~mask]
            hz, frames, tracks = replay(f, b)
            stages.extend(notches(f, hz, frames, tracks))
            test = train(f, b)
            power = power_pair(hz, frames)
            for choice in candidates:
                if choice["preference"]:
                    checks.append(validate(f, b, test, current, choice, power))
    return rotors, stages, frontier, checks


if __name__ == "__main__":
    for name, rows in zip(FILES, study(), strict=True):
        with (ROOT / "build" / f"{name}.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=list(rows[0]), lineterminator="\n"
            )
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {
                        k: round(float(v), 9)
                        if isinstance(v, (float, np.floating))
                        else v
                        for k, v in row.items()
                    }
                )
