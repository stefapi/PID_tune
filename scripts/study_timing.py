"""V15: group and whole-flight validation. No timing adjustment on test signals."""

import csv
from dataclasses import asdict
from pathlib import Path

import numpy as np
from study_multiflight import compatible, load
from study_temporal import metrics
from timing import train


def calibrate(groups, measured, predicted):
    """Fit one scalar on the first third of populated chronological groups."""
    keys = np.unique(groups)
    if len(keys) < 3:
        raise ValueError("insufficient groups")
    early = groups < keys[len(keys) // 3]
    x = predicted[early]
    energy = np.sum(x * x)
    if energy <= 1e-12:
        raise ValueError("missing excitation")
    gain = max(0.0, np.sum(x * measured[early]) / energy)
    return gain, ~early


def study():
    flights, sessions = load()
    delays = []
    rows = []
    calibration = []
    for src in flights:
        p = src.profile
        model = train(src, sessions[p.name])
        for regime, timing in model.timing.items():
            for kind, path in asdict(timing).items():
                delays.append(
                    {
                        "source": p.name,
                        "axis": p.axis,
                        "regime": regime,
                        "split_motor_pct": model.regimes.split,
                        "path": kind,
                        **path,
                    }
                )
        for dst in flights:
            same = src is dst
            if not same and not compatible(p, dst.profile):
                continue
            b = dst.blocks[:, dst.groups % 5 >= 3] if same else dst.blocks
            y, pred = model.predict(b)
            pid_match = int(np.array_equal(p.pid, dst.profile.pid))
            if not same:
                for label in (
                    "v13",
                    "filter_variable",
                    "command_linear",
                    "joint_linear",
                ):
                    obs = y["acceleration"]
                    estimate = pred[label]
                    scale, late = calibrate(dst.groups, obs, estimate)
                    for method, factor in (("fixed", 1.0), ("calibrated", scale)):
                        scores = metrics(obs[late], estimate[late] * factor)
                        calibration.append(
                            {
                                "source": p.name,
                                "target": dst.profile.name,
                                "pid_match": pid_match,
                                "axis": p.axis,
                                "variant": label,
                                "method": method,
                                "gain": factor,
                                "early": int((~late).sum()),
                                "late": int(late.sum()),
                                "explained_pct": 100 - scores["relative"] ** 2 / 100,
                                **scores,
                            }
                        )
            for name, v in pred.items():
                signal = (
                    "rpm_squared"
                    if name.startswith(("motor", "single"))
                    else "acceleration"
                )
                score = metrics(y[signal], v)
                # Retrospective scale diagnostic only, never fed back into a predictor.
                gain = max(0.0, np.sum(v * y[signal]) / np.sum(v * v))
                oracle = 100 * (
                    1 - np.sum((y[signal] - gain * v) ** 2) / np.sum(y[signal] ** 2)
                )
                rows.append(
                    {
                        "source": p.name,
                        "target": dst.profile.name,
                        "pid_match": pid_match,
                        "axis": p.axis,
                        "split": "groups" if same else "flight",
                        "signal": signal,
                        "variant": name,
                        "windows": len(v),
                        "oracle_gain": gain,
                        "oracle_explained_pct": oracle,
                        "explained_pct": 100 - score["relative"] ** 2 / 100,
                        **score,
                    }
                )
    return delays, rows, calibration


def write(folder):
    for name, rows in zip(("delays", "timing", "calibration"), study(), strict=True):
        with (folder / f"{name}.csv").open("w", newline="") as stream:
            w = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            w.writeheader()
            for row in rows:
                w.writerow(
                    {
                        k: round(float(v), 6)
                        if isinstance(v, (float, np.floating))
                        else v
                        for k, v in row.items()
                    }
                )


if __name__ == "__main__":
    folder = Path(__file__).resolve().parents[1] / "build"
    folder.mkdir(exist_ok=True)
    write(folder)
