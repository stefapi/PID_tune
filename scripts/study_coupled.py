"""Compare coupled and aerodynamic corrections on held-out Acro blocks and flights."""

import csv
import sys
from contextlib import closing
from dataclasses import dataclass

import numpy as np
from coupled import (
    VARIANTS,
    Envelope,
    disturbance_design,
    disturbance_rms,
    envelope,
    simulate,
    train,
)
from propulsion import FIELDS, windows
from study_closed_loop import ROOT

from pid_tune.analysis.explorer import Traces
from pid_tune.blackbox.settings import AXES
from pid_tune.importer import Library


def mixer(b):
    # Regress all three efforts together to separate simultaneous manoeuvres.
    contrast = b[6:10] - b[6:10].mean(0)
    signals = b[17:20]
    design = (signals - signals.mean(-1, keepdims=True)).reshape(3, -1).T
    beta, _, rank, _ = np.linalg.lstsq(design, contrast.reshape(4, -1).T, rcond=None)
    signs = np.sign(beta)
    if (
        rank != 3
        or not np.array_equal(signs @ signs.T, 4 * np.eye(3))
        or signs.sum(axis=1).any()
    ):
        raise ValueError("ambiguous mixer")
    return signs


def get_windows(data, j, *, channels=(), contacts=False):
    extra = [f"setpoint[{k}]" for k in range(3)]
    groups = []
    for k in range(3):
        names = [f"axis{term}[{k}]" for term in "PIDF"]
        if (
            k == 2
            and names[2] not in data.values
            and data.session["parameters"]["yawPID"]["value"]["D"] == 0
        ):
            names.pop(2)
        groups.append(slice(14 + len(extra), 14 + len(extra) + len(names)))
        extra.extend(names)
    b, g = windows(data, j, extra=[*extra, *channels], contacts=contacts)
    return np.concatenate(
        [b[:17], np.stack([b[s].sum(0) for s in groups]), b[groups[-1].stop :]]
    ), g


@dataclass(frozen=True)
class Noise:
    context: Envelope
    pilot: Envelope
    constant: np.ndarray
    drop_threshold: float

    @classmethod
    def learn(cls, fit, b):
        active = b[:, b[0].std(1) >= 5]
        if not active.shape[1]:
            raise ValueError("no active training windows")
        x = disturbance_design(active, fit.body.model.rate)
        rms = disturbance_rms(fit, active).T
        return cls(
            envelope(x, rms),
            envelope(x[:, -2:], rms),
            np.median(np.log1p(rms), axis=0),
            float(np.quantile(x[:, 2], 0.75)),
        )

    def errors(self, fit, b):
        x = disturbance_design(b, fit.body.model.rate)
        observed = np.log1p(disturbance_rms(fit, b)).T
        estimates = {
            "context": self.context.predict(x),
            "pilot": self.pilot.predict(x[:, -2:]),
            "constant": self.constant,
        }
        scores = [
            {
                name: round(float(np.mean(abs(value - observed)[:, i])), 4)
                for name, value in estimates.items()
            }
            for i in range(len(VARIANTS))
        ]

        # Subgroups defined by commands and load alone, before scoring gyro errors.
        masks = {
            "multi": (b[14:17].std(-1) >= 5).sum(0) >= 2,
            "drop": x[:, 2] > self.drop_threshold,
        }
        for label, mask in masks.items():
            error = 100 * np.sqrt(fit.errors(b[:, mask])) if mask.any() else None
            for i, score in enumerate(scores):
                score[label + "_windows"] = int(mask.sum())
                score[label + "_error"] = (
                    round(float(error[i]), 3) if error is not None else ""
                )
        return scores


def assess(blocks, groups, session, j):
    active = blocks[0].std(axis=1) >= 5
    fitting = blocks[:, groups % 5 < 3]
    fit = train(fitting, session, j, mixer(fitting))
    validation = blocks[:, (groups % 5 == 3) & active]
    test = blocks[:, (groups % 5 == 4) & active]
    if not test.shape[1]:
        raise ValueError("no test")
    selected = int(fit.errors(validation).argmin()) if validation.shape[1] >= 3 else 0
    errs = fit.errors(test)
    env = Noise.learn(fit, fitting)
    cv = []
    for fold in range(5):
        a = blocks[:, groups % 5 != fold]
        b = blocks[:, (groups % 5 == fold) & active]
        if not b.shape[1]:
            continue
        try:
            cv.append(train(a, session, j, mixer(a)).errors(b))
        except ValueError as exc:
            print(AXES[j], fold, exc, file=sys.stderr)
    if not cv:
        raise ValueError("no usable folds")
    return fit, selected, errs, np.array(cv), env, env.errors(fit, test)


def study():
    records = {}
    cache = ROOT / "build/closed-loop"
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            s = library.import_file(path)["sessions"][0]
            names = [f"{k}[{i}]" for i in range(3) for k in FIELDS] + [
                f"{k}[{i}]" for i in range(4) for k in ("motorPercent", "eRPM")
            ]
            data = Traces(cache / s["arrow"], s, [*names, "motorMargin"])
            reserved = []
            rows = []
            for j, axis in enumerate(AXES):
                try:
                    blocks, groups = get_windows(data, j)
                    fit, selected, errs, cv, env, noise = assess(blocks, groups, s, j)
                except ValueError as exc:
                    print(path.name, axis, exc, file=sys.stderr)
                    continue
                identity = tuple(s[k] for k in ("craft", "board", "firmware"))
                records[path.name, axis] = (
                    fit,
                    blocks[:, blocks[0].std(1) >= 5],
                    identity,
                    env,
                )
                reserved.append(blocks[:, groups % 5 == 4])
                for i, v in enumerate(VARIANTS):
                    rows.append(
                        {
                            "source": path.name,
                            "target": path.name,
                            "axis": axis,
                            "variant": v,
                            "selected": int(i == selected),
                            "error": round(100 * np.sqrt(errs[i]), 3),
                            "folds": len(cv),
                            "cv": round(100 * np.sqrt(cv[:, i].mean()), 3),
                            "wins": int((cv[:, i] < cv[:, 0]).sum()),
                            "weights": " ".join(f"{z:.4g}" for z in fit.weights[i]),
                            "rmse": "",
                            "clip_pct": "",
                            **noise[i],
                        }
                    )
            if len(reserved) == 3:
                fits = [records[path.name, axis][0] for axis in AXES]
                if not all(np.array_equal(b[6:], reserved[0][6:]) for b in reserved):
                    raise ValueError("unsynchronized axes")
                out, clip = simulate(fits, reserved)
                tail = slice(round(0.1 * s["measured_hz"]), None)
                for row in rows:
                    j = AXES.index(row["axis"])
                    i = VARIANTS.index(row["variant"])
                    active = reserved[j][0].std(1) >= 5
                    residual = out[j, i, active, tail] - reserved[j][1, active, tail]
                    row.update(
                        rmse=round(np.sqrt(np.mean(residual**2)), 3),
                        clip_pct=round(100 * clip[i, active, tail].mean(), 3),
                    )
            yield from rows
    for (name, axis), (fit, _, identity, env) in records.items():
        for (target, other), (other_fit, test, key, _) in records.items():
            if name == target or axis != other or not all(identity) or identity != key:
                continue
            rate = fit.body.model.rate
            if abs(rate / other_fit.body.model.rate - 1) > 0.0002 or not np.array_equal(
                fit.signs, other_fit.signs
            ):
                raise ValueError("incompatible target")
            errors = fit.errors(test)
            noise = env.errors(fit, test)
            for i, v in enumerate(VARIANTS):
                yield {
                    "source": name,
                    "target": target,
                    "axis": axis,
                    "variant": v,
                    **noise[i],
                    "error": round(100 * np.sqrt(errors[i]), 3),
                }


if __name__ == "__main__":
    rows = list(study())
    w = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
