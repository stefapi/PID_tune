"""V21. Freeze joint PID choices on ordinary flight and replay held-out gestures."""

import csv
from contextlib import closing
from dataclasses import dataclass
from itertools import product

import numpy as np
from propulsion import FIELDS
from quad import (
    Body,
    chunks,
    d_boost,
    filtered_acceleration,
    fit_motors,
    rotor_signals,
    schedules,
    simulate,
)
from robust import grid
from study_coupled import ROOT, get_windows
from windup import Controller

from pid_tune.analysis.explorer import Traces
from pid_tune.blackbox.headers import sessions
from pid_tune.blackbox.settings import AXES
from pid_tune.importer import Library


@dataclass
class Log:
    name: str
    rate: float
    h: dict
    ctrl: Controller
    pid: np.ndarray
    body: Body
    b: np.ndarray
    groups: np.ndarray


def load(*, battery=False, unfiltered=False):
    cache = ROOT / "build/closed-loop"
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            s = library.import_file(path)["sessions"][0]
            h = next(sessions(path)).headers
            pid = np.array([list(map(int, h[a + "PID"].split(","))) for a in AXES])
            names = [f"{k}[{i}]" for i in range(3) for k in FIELDS] + [
                f"{k}[{i}]" for k in ("motorPercent", "eRPM") for i in range(4)
            ]
            raw = [f"gyroUnfilt[{i}]" for i in range(3)] if unfiltered else []
            voltage = ["vbatLatest"] if battery and "vbatLatest" in s["fields"] else []
            data = Traces(
                cache / s["arrow"],
                s,
                [*names, "motorMargin", "setpoint[3]", *voltage, *raw],
            )
            if "axisD[2]" not in data.values and pid[2, 2] == 0:
                data.values["axisD[2]"] = np.zeros_like(data.time)
            channels = ["setpoint[3]"] + [
                f"{k}[{i}]"
                for k in ("gyroADC", "axisI", "axisD", "axisP", "axisF")
                for i in range(3)
            ]
            b, g = get_windows(
                data, 0, contacts=True, channels=channels + voltage + raw
            )
            rate = s["measured_hz"]
            body = Body.fit(b[:, g % 5 < 3], rate)
            yield Log(
                path.name, rate, h, Controller.read(path, "roll"), pid, body, b, g
            )


def diagnostics(f):
    b = f.b[:, f.groups % 5 == 4]
    shared = fit_motors(f.b[:, f.groups % 5 < 3], f.rate, True)
    result = []
    for ms in (10, 20, 50):
        u, x, y = chunks(b, round(f.rate * ms / 1000))

        def errors(pred, actual=y):
            return 1000 * np.sqrt(((pred - actual) ** 2).mean(1))

        values = [
            errors(x),
            errors(shared.predict(u, x)),
            errors(f.body.motors.predict(u, x)),
        ]
        for j in range(4):
            result.append(
                {
                    "flight": f.name,
                    "motor": j,
                    "horizon_ms": ms,
                    "tau_ms": -1000 / f.rate / np.log(f.body.motors.pole[j]),
                    "hold": values[0][j],
                    "shared": values[1][j],
                    "individual": values[2][j],
                }
            )
    return result


def control_check(f):
    b = f.b[:, f.groups % 5 == 4]
    avg, derivative, observed = rotor_signals(b, b[21:24], f.rate, f.body.signs)
    gain, lead = f.body.gains[:, :, None]
    residual = observed - gain * avg - lead * derivative
    explained = 1 - np.sum(residual**2, axis=1) / np.sum(observed**2, axis=1)
    p, ag, tpa = schedules(f.h, b, f.rate)
    err = b[14:17] - b[21:24]
    plain = 0.032029 * f.pid[:, 0, None, None] * err
    acc = filtered_acceleration(f.h, b[21:24], f.rate)
    d = f.pid[:, 2, None, None]
    ceiling = np.array(f.h["d_max"].split(","), float)[:, None, None]
    boosted = d + np.maximum(0, ceiling - d) * d_boost(f.h, acc, b[33:36], f.rate)
    tail = round(0.1 * f.rate)

    def rms(x):
        return np.sqrt(np.mean(x[..., tail:] ** 2))

    for j in range(3):
        relax = (
            f.ctrl.histories(np.concatenate((b[14 + j : 15 + j], b[1:14])), f.rate)[1]
            if j < 2
            else 1
        )
        ki = f.pid[j, 1] * 0.244381 * (2.5 if j == 2 else 1)

        def ierror(change, actual):
            step = round(0.02 * f.rate)
            total = np.cumsum(change / f.rate, axis=-1)
            return rms((total - actual)[:, step:] - (total - actual)[:, :-step])

        delta = err[j] * relax
        derivative = -0.000529 * acc[j]
        yield {
            "flight": f.name,
            "axis": AXES[j],
            "body_r2": explained[j],
            "p_plain": rms(plain[j] - b[30 + j]),
            "p_scheduled": rms(plain[j] * p[j] - b[30 + j]),
            "i_plain": ierror(ki * delta, b[24 + j]),
            "i_ag": ierror((ki + ag[j]) * delta, b[24 + j]),
            "d_plain": rms(d[j] * derivative - b[27 + j]),
            "d_tpa": rms(d[j] * derivative * tpa - b[27 + j]),
            "d_max": rms(boosted[j] * derivative * tpa - b[27 + j]),
        }


def options(f, rows):
    choices = []
    balanced = []
    for axis in AXES:
        ids = [int(r["v20"]) for r in rows if r["axis"] == axis]
        choices.append(sorted({0, *ids}))
        balanced.append(
            next(
                (
                    int(r["v20"])
                    for r in rows
                    if r["axis"] == axis and r["preference"] == "balanced"
                ),
                0,
            )
        )
    indices = list(product(*choices))
    axes = [
        np.rint(grid(pid) * pid).astype(int) if pid.min() > 0 else pid[None]
        for pid in f.pid
    ]
    return (
        indices,
        np.array([[a[i] for a, i in zip(axes, ids, strict=True)] for ids in indices]),
        indices.index(tuple(balanced)),
    )


def score(f, candidates, mask, body):
    active = np.max(f.b[14:17].std(2), axis=0) >= 5
    b = f.b[:, mask & active]
    if not b.shape[1]:
        raise ValueError("no active window")
    tracking, effort, loss = simulate(body, b, f.rate, f.h, f.ctrl, f.pid, candidates)
    gain = 100 * (1 - tracking / np.maximum(tracking[0], 1e-9))
    extra = 100 * (effort - effort[0]) / np.maximum(effort[0], 1e-9)
    penalty = np.maximum(0, loss - loss[0])
    return np.column_stack((gain, gain.mean(1) - penalty, extra.max(1), penalty))


def allowed(values):
    return (
        np.isfinite(values).all(1)
        & (values[:, :3].min(1) >= -2)
        & (values[:, 4] <= 2)
        & (values[:, 3] >= 0.1)
    )


def choose(indices, results):
    ok = np.logical_and.reduce([allowed(r) for r in results])
    floor = np.minimum.reduce([r[:, 3] for r in results])

    def best(mask):
        return int(np.argmax(np.where(mask, floor, -np.inf))) if mask.any() else 0

    joint = best(ok)
    ids = np.array(indices)
    independent = tuple(
        indices[best(ok & (np.count_nonzero(ids, axis=1) == 1) & (ids[:, j] != 0))][j]
        for j in range(3)
    )
    return joint, indices.index(independent)


def study():
    logs = {f.name: f for f in load()}
    with (ROOT / "data/reference/windup.csv").open() as stream:
        old = list(csv.DictReader(stream))
    plans = []
    for name, mode in sorted({(r["target"], r["mode"]) for r in old}):
        f = logs[name]
        rows = [r for r in old if r["target"] == name and r["mode"] == mode]
        sources = [f]
        if mode == "transfer":
            names = {n for r in rows for n in r["sources"].split()}
            if name in names or len(names) != 2:
                raise ValueError("invalid transfer")
            sources = [logs[n] for n in sorted(names)]
        ids, candidates, balanced = options(f, rows)
        selection = [score(s, candidates, s.groups % 5 == 3, s.body) for s in sources]
        joint, solo = choose(ids, selection)
        plans.append(
            (
                f,
                mode,
                sources,
                ids,
                candidates,
                selection,
                {"v20_balanced": balanced, "independent": solo, "joint": joint},
            )
        )
    decisions = []
    for f, mode, sources, ids, candidates, selection, choices in plans:
        mask = f.groups % 5 == 4 if mode == "local" else np.ones(len(f.groups), bool)
        selected = sorted({0, *choices.values()})
        tests = [score(f, candidates[selected], mask, s.body) for s in sources]
        for label, j in choices.items():
            k = selected.index(j)
            decisions.append(
                dict(
                    target=f.name,
                    mode=mode,
                    sources=" ".join(s.name for s in sources),
                    method=label,
                    combinations=len(ids),
                    indices=" ".join(map(str, ids[j])),
                    changed=np.count_nonzero(ids[j]),
                    selection=min(r[j, 3] for r in selection),
                    test=min(r[k, 3] for r in tests),
                    **{
                        axis: min(r[k, a] for r in tests) for a, axis in enumerate(AXES)
                    },
                    extra_d=max(r[k, 4] for r in tests),
                    loss_pp=max(r[k, 5] for r in tests),
                    passed=int(all(allowed(r)[k] for r in tests)) if j else "",
                )
            )
    return (
        decisions,
        [r for f in logs.values() for r in diagnostics(f)],
        [r for f in logs.values() for r in control_check(f)],
    )


if __name__ == "__main__":
    for name, rows in zip(("quad", "rotors", "schedules"), study(), strict=True):
        with (ROOT / "build" / f"{name}.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=list(rows[0]), lineterminator="\n"
            )
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {
                        k: round(float(v), 7)
                        if isinstance(v, (float, np.floating))
                        else v
                        for k, v in row.items()
                    }
                )
