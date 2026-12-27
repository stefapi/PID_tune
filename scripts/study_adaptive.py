"""V27. Ordinary flight validation and blind AOS profile changes."""

import csv
from contextlib import closing

import numpy as np
from adaptive import BASE, fit, spectra
from instrumental import controller, reclose
from study_closed_loop import AOS
from study_instrumental import compare, cross_check
from study_multiflight import references
from study_quad import AXES, ROOT, load

from pid_tune.importer import Library

FILES = (
    "adaptive_local",
    "adaptive_weights",
    "adaptive_paths",
    "adaptive_changes",
    "adaptive_cross",
)


def freeze(f, profiles):
    hz = np.fft.rfftfreq(f.b.shape[-1], 1 / f.rate)
    hz = hz[(hz >= 5) & (hz <= 60)]
    m = fit(f.b, f.groups, f.rate, hz)
    coeff = controller(f, f.b, hz, m.signs)
    integ = 1 / (f.rate * np.expm1(2j * np.pi * hz / f.rate))
    plants = {k: v * integ[:, None, None] for k, v in m.responses.items()}
    for target, pid in profiles.items():
        if target == f.name:
            continue
        if np.any(f.pid <= 0) or np.any(pid <= 0):
            raise ValueError("inactive profile gain")
        curves = {
            k: (reclose(g, coeff, np.ones((3, 3))), reclose(g, coeff, pid / f.pid))
            for k, g in plants.items()
        }
        yield f.name, target, f.pid, pid, hz, curves


def study():
    flights = {f.name: f for f in load(battery=True)}
    local, weights, paths = [], [], []
    for name, f in flights.items():
        train = f.groups % 5 < 3
        m = fit(f.b[:, train], f.groups[train], f.rate)
        hz, u, y, _ = spectra(f.b[:, f.groups % 5 == 4], m.signs, f.rate)
        for j, axis in enumerate(AXES):
            local.append(
                dict(
                    flight=name,
                    axis=axis,
                    **{
                        k: 100
                        * np.linalg.norm((y - g @ u)[:, j])
                        / np.linalg.norm(y[:, j])
                        for k, g in m.responses.items()
                    },
                )
            )
            for n, h in enumerate(hz):
                weights.append(
                    dict(
                        flight=name,
                        axis=axis,
                        hz=h,
                        skill=m.first[n, j],
                        **dict(zip(BASE, m.mix[:, n, j], strict=True)),
                        **{
                            f"physical_{k}": v
                            for k, v in zip(BASE[:-1], m.physical[:, n, j], strict=True)
                        },
                    )
                )
            for i, other in enumerate(AXES):
                if i != j:
                    paths.append(
                        {
                            "flight": name,
                            "input": other,
                            "output": axis,
                            "min_gain": m.path_gain[j, i],
                            "agreement": m.agreement[j, i],
                            "kept": int(m.keep[j, i]),
                            "delay_ms": 1000 * m.delay[j, i] / f.rate,
                            "tau_ms": m.tau[j, i],
                        }
                    )
    profiles = {n: flights[n].pid for n in AOS}
    plans = [p for n in AOS for p in freeze(flights[n], profiles)]
    with closing(Library(ROOT / "build/closed-loop")) as library:
        sessions = {
            n: library.import_file(ROOT / "data/blackbox/chirp" / n)["sessions"][0]
            for n in AOS
        }
    refs = references(sessions)
    return (
        local,
        weights,
        paths,
        list(compare(plans, refs)),
        list(cross_check(plans, sessions, refs)),
    )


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
