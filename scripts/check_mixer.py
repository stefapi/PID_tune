"""Conditional motor reconstruction on held-out ordinary gestures, before PID search."""

import csv
from pathlib import Path

import numpy as np
from motor_reserve import Config, allocate, inverse_thrust, thrust_curve
from study_closed_loop import ROOT
from study_coupled import mixer
from study_multiflight import load
from study_reserve import config


def check():
    flights, _ = load()
    for f in flights:
        if f.profile.axis != "roll":
            continue
        signs = mixer(f.blocks[:, f.groups % 5 < 3])
        b = f.blocks[:, f.groups % 5 == 4]
        motors = b[6:10]
        cfg = config(f)

        yaw = Config.read(ROOT / "data/blackbox/chirp" / f.profile.name, "yaw")
        limits = np.array([cfg.limit, cfg.limit, yaw.limit])[:, None, None]
        effort = np.clip(b[17:20], -limits, limits)
        diff = np.einsum("am,awt->mwt", signs, effort) * 0.1
        row = {
            "source": f.profile.name,
            "windows": b.shape[1],
            "thrust": cfg.thrust,
            "limit": cfg.limit,
            "yaw_limit": yaw.limit,
        }
        for label, thrust in (("linear", 0.0), ("configured", cfg.thrust)):
            c = inverse_thrust(motors, thrust).mean(0)
            factor, shift = allocate(diff.min(0), diff.max(0), c)
            err = thrust_curve(c + shift + factor * diff, thrust) - motors
            row[label + "_rmse"] = round(float(np.sqrt(np.mean(err**2))), 6)
            row[label + "_p95"] = round(float(np.percentile(abs(err), 95)), 6)
        yield row


if __name__ == "__main__":
    results = list(check())
    with (Path(__file__).resolve().parents[1] / "build/mixer.csv").open(
        "w", newline=""
    ) as stream:
        writer = csv.DictWriter(
            stream, fieldnames=list(results[0]), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(results)
