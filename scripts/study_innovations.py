"""V35. Paired forecast and time-varying filter benchmarks."""

import csv

import numpy as np
from innovations import innovations
from study_quad import AXES, ROOT, load
from temporal_notches import replay
from vibration import fft
from vibration import replay as frozen

FILES = ("innovations", "temporal_notches")


def compare(f, b):
    hz, frames, _ = frozen(f, b)
    rpm, dyn = replay(f, b)

    def spectrum(x):
        return abs(fft(x.reshape(*x.shape[:-1], -1, 128)))[:, :, 1:]

    raw, old_rpm, old, actual = frames[:4]
    new_rpm, new = map(spectrum, (rpm, dyn))
    for j, axis in enumerate(AXES):
        for lo, hi in ((60, 300), (300, 600)):
            use = (hz > lo) & (hz <= hi)
            obs = actual[j, ..., use]
            norm = np.linalg.norm(obs)
            row = {"flight": f.name, "axis": axis, "low": lo, "high": hi}
            for key, source in (
                ("raw", raw),
                ("rpm34", old_rpm),
                ("combined34", old),
                ("rpm35", new_rpm),
                ("combined35", new),
            ):
                row[key] = 100 * np.linalg.norm(source[j, ..., use] - obs) / norm
            row["measured_db"] = 20 * np.log10(norm / np.linalg.norm(raw[j, ..., use]))
            row["modeled_db"] = 20 * np.log10(
                np.linalg.norm(new[j, ..., use]) / np.linalg.norm(raw[j, ..., use])
            )
            yield row


def study():
    forecasts, filters = [], []
    for f in load(battery=True, unfiltered=True):
        mask = f.groups % 5 < 3
        for ms, base, gain, control in innovations(f, mask):
            for k, signal in enumerate(("gyroADC", "gyroUnfilt")):
                for j, axis in enumerate(AXES):
                    i = k * 3 + j
                    forecasts.append(
                        {
                            "flight": f.name,
                            "axis": axis,
                            "signal": signal,
                            "ms": ms,
                            "baseline_rmse": base[i],
                            "skill": gain[i],
                            "shifted": control[i],
                        }
                    )
        filters.extend(compare(f, f.b[:, ~mask]))
    return forecasts, filters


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
