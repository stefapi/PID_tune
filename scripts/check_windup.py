"""Count rail hits once per log and compare motor reconstruction on held-out windows."""

import csv

import numpy as np
from motor_reserve import allocate, inverse_thrust, thrust_curve
from study_closed_loop import ROOT
from study_coupled import mixer
from study_multiflight import load
from windup import Controller, Replay

from pid_tune.analysis.explorer import Traces


def audit():
    clean, sessions = load()
    signs = {
        f.profile.name: mixer(f.blocks[:, f.groups % 5 < 3])
        for f in clean
        if f.profile.axis == "roll"
    }
    for f in load(contacts=True)[0]:
        p = f.profile
        if p.axis != "roll":
            continue
        s = sessions[p.name]
        names = [f"motorPercent[{k}]" for k in range(4)]
        data = Traces(ROOT / "build/closed-loop" / s["arrow"], s, names)
        mask = np.zeros(len(data.time), bool)
        for start, end in s["free_flight_ranges"]:
            mask[start:end] = True
        motors = np.stack([data.values[k][mask] for k in names])
        row = {
            "source": p.name,
            "samples": mask.sum(),
            "contact": ((motors.min(0) <= 0) | (motors.max(0) >= 100)).sum(),
            "full": (np.ptp(motors, axis=0) >= 99.9).sum(),
        }
        b = f.blocks[:, f.groups % 5 == 4]
        ctrl = Controller.read(ROOT / "data/blackbox/chirp" / p.name, p.axis)
        state = Replay(ctrl, b, p.rate, signs[p.name])
        diff = state.raw - state.raw.mean(0)
        t = ctrl.config.thrust
        measured = b[6:10]
        tail = slice(round(0.1 * p.rate), None)
        for label, idle in (
            ("fixed", 0),
            ("dynamic", state.estimated),
            ("bounded", state.idle),
        ):
            normalized = np.clip((measured - 100 * idle) / (1 - idle), 0, 100)
            c = inverse_thrust(normalized, t).mean(0)
            scale, shift = allocate(diff.min(0), diff.max(0), c)
            estimated = 100 * idle + (1 - idle) * thrust_curve(
                c + shift + scale * diff, t
            )
            err = (estimated - measured)[..., tail]
            row[label + "_rmse"] = round(float(np.sqrt(np.mean(err**2))), 7)
        yield row


if __name__ == "__main__":
    rows = list(audit())
    with (ROOT / "build/idle.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
