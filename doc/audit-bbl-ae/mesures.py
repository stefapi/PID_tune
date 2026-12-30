"""Exploratory raw measurements for the 19 Betaflight 4.x files in this audit.
Run from the repository root with PYTHONPATH=src .venv/bin/python doc/audit-bbl-ae/mesures.py
"""

import csv
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from pid_tune.analysis.explorer import Traces
from pid_tune.analysis.timeline import intervals
from pid_tune.blackbox.headers import sessions
from pid_tune.importer import Library


def cases(lib):
    for p in sorted(Path("data/blackbox").glob("*.bbl")):
        headers = list(sessions(p))
        if not headers or not headers[0].headers.get(
            "Firmware revision", ""
        ).startswith(("Betaflight 4.3.1 ", "Betaflight 4.5.1 ")):
            continue
        f = lib.import_file(p)
        for s, h in zip(f["sessions"], headers, strict=True):
            if (
                s["family"] not in ("unknown", "4.3.x", "4.5.x")
                or not s["capabilities"]["clock_valid"]
            ):
                raise ValueError(
                    f"{p} · vérifier la version du décodeur et les échelles"
                )
            keys = [
                k
                for k in s["fields"]
                if k.startswith(
                    (
                        "setpoint",
                        "gyroADC",
                        "motor[",
                        "axisD",
                        "vbat",
                        "axisI",
                        "flightMode",
                        "failsafe",
                        "rxSignal",
                        "rxFlight",
                    )
                )
            ]
            t = Traces(lib.cache.path / s["arrow"], s, keys)
            # Restore the original integer throttle counts used by the AE audit.
            if s["fields"]["setpoint[3]"]["unit"] == "%":
                t.values["setpoint[3]"] = np.rint(t.values["setpoint[3]"] * 10)
            yield (
                p.stem + (":" + str(s["index"]) if len(f["sessions"]) > 1 else ""),
                s,
                h.headers,
                t,
            )


def rms(x):
    return float(np.sqrt(np.mean(x * x)))


def stats(n, s, h, t, flag):
    """Measure raw counts separately for each recorded mode mask."""
    v = t.values
    rate = s["measured_hz"]
    mask = (
        (v["flightModeFlags"] == flag)
        & (v["rxSignalReceived"] == 1)
        & (v["rxFlightChannelsValid"] == 1)
        & (v["failsafePhase"] == 0)
        & (v["setpoint[3]"] >= 150)
    )
    motor = np.stack([v[f"motor[{i}]"] for i in range(4)], 1)
    record = {
        "file": n.split(":")[0] + ".bbl",
        "session": s["index"],
        "flags": flag,
        "frames": s["frames"],
        "sec": round(s["duration_s"], 2),
        "hz": rate,
        "selected_s": round(mask.sum() / rate, 2),
        "gas": np.median(v["setpoint[3]"][mask]),
        "bat": np.median(v["vbatLatest"][mask]),
        "limit_pct": round(
            100
            * np.mean(
                np.max(motor[mask], axis=1) >= int(h["motorOutput"].split(",")[1])
            ),
            2,
        ),
    }
    for z in (
        "rollPID",
        "pitchPID",
        "yawPID",
        "ff_weight",
        "d_min",
        "simplified_master_multiplier",
        "simplified_i_gain",
        "simplified_d_gain",
        "simplified_feedforward_gain",
    ):
        record[z] = h.get(z)
    for i, a in enumerate("RPY"):
        x, y = [
            np.asarray(v[k + f"[{i}]"], dtype=float) for k in ("setpoint", "gyroADC")
        ]
        d = np.asarray(v.get(f"axisD[{i}]", x * 0.0), dtype=float)
        good = mask & np.isfinite(x + y + d)
        e = x - y
        A = rms(x[good])
        E = rms(e[good])
        record.update(
            {
                a + "_cmd": round(A, 2),
                a + "_err": round(E, 2),
                a + "_rel": round(100 * E / A, 1) if A else None,
                a + "_I": round(rms(v[f"axisI[{i}]"][good].astype(float)), 2),
                a + "_D": round(rms(d[good]), 2),
            }
        )
        # All lags must be compared on the same samples within each run.
        scores = []
        m = round(rate * 0.15)
        sel = np.concatenate(
            [np.arange(j, k - m) for j, k in intervals(good) if k - j > m]
        )
        for z in range(m + 1):
            scores.append(rms(x[sel] - y[sel + z]))
        record[a + "_lagms"] = (
            round(1000 * np.argmin(scores) / rate, 1) if rms(x[sel]) else None
        )
        record[a + "_aligned"] = (
            round(100 * min(scores) / rms(x[sel]), 1) if rms(x[sel]) else None
        )
        if i == 0:
            ts = (t.time.astype(float) - float(t.time[0])) / 1e6
            peak = np.argmax(abs(e) * good)
            record["R_peak_s"] = round(ts[peak], 3)
            trimmed = good & (abs(ts - ts[peak]) > 0.15)
            record["R_trim_rel"] = round(100 * rms(e[trimmed]) / rms(x[trimmed]), 2)
        size = round(0.128 * rate)
        taper = np.hanning(size)
        freq = np.fft.rfftfreq(size, 1 / rate)
        band = (freq >= 80) & (freq <= 300)
        spec = []
        quiet = []
        for j, k in intervals(good):
            for u in range(j, k - size + 1, size):
                w = slice(u, u + size)
                z = np.stack([d[w], y[w]])
                p = (
                    abs(
                        np.fft.rfft((z - z.mean(1, keepdims=True)) * taper, axis=1)[
                            :, band
                        ]
                    )
                    ** 2
                    * 2
                    / size
                    / np.dot(taper, taper)
                )
                spec.append(p)
                if np.ptp(x[w]) <= 20:
                    quiet.append(p)
        for kind, ps in [("all", spec), ("quiet", quiet)]:
            record[a + "_" + kind + "_n"] = len(ps)
            if ps:
                for l, name in enumerate(("D", "G")):
                    pow = np.array(ps)[:, l, :]
                    record[a + "_" + kind + name] = round(
                        float(np.median(np.sqrt(pow.sum(1)))), 2
                    )
                    record[a + "_" + kind + name + "95"] = round(
                        float(np.percentile(np.sqrt(pow.sum(1)), 95)), 2
                    )
                    record[a + "_" + kind + name + "Hz"] = round(
                        float(freq[band][np.median(pow, axis=0).argmax()])
                    )
    if "axisD[2]" not in v:
        for key in list(record):
            if key.startswith("Y_") and "D" in key:
                del record[key]
    return record


def run(lib):
    records = {}
    groups = defaultdict(dict)
    for n, s, h, t in cases(lib):
        for flag in (1, 3):
            if np.sum(t.values["flightModeFlags"] == flag) > 100:
                records[n, flag] = stats(n, s, h, t, flag)
        v = t.values
        g = n.split("_")[0]
        if g not in ("ff", "i", "pd", "m"):
            continue
        a = 1 if g in ("ff", "i") else 3
        valid = (
            (v["flightModeFlags"] == a)
            & (v["rxSignalReceived"] == 1)
            & (v["rxFlightChannelsValid"] == 1)
            & (v["failsafePhase"] == 0)
            & (v["setpoint[3]"] >= 150)
        )
        rate = s["measured_hz"]
        sz = round(rate * 0.25)
        x = v["setpoint[0]"].astype(float)
        y = v["gyroADC[0]"]
        d = v["axisD[0]"].astype(float)
        cells = defaultdict(list)
        for start, stop in intervals(valid):
            for j in range(start, stop - sz + 1, sz):
                w = slice(j, j + sz)
                cmd = rms(x[w])
                if cmd < 50:
                    continue
                slope = rms(x[j + 10 : j + sz] - x[j : j + sz - 10])
                key = (
                    int(cmd // 50),
                    int(slope // 10),
                    int(np.mean(v["setpoint[3]"][w]) // 100),
                )
                cells[key].append((rms(x[w] - y[w]) / cmd * 100, rms(d[w])))
        groups[g][n] = cells
    # Give each common command/throttle class one vote, regardless of duration.
    for g, ss in groups.items():
        common = sorted(set.intersection(*(set(k) for k in ss.values())))

        for n, data in ss.items():
            record = records[n, 1 if g in ("ff", "i") else 3]
            record["cells"] = len(common)
            record["windows"] = sum(len(data[k]) for k in common)
            record["matched_R_rel"], record["matched_R_D"] = np.round(
                np.mean([np.median(data[k], axis=0) for k in common], axis=0), 2
            )
    with (
        Path(__file__)
        .with_name("mesures.csv")
        .open("w", newline="", encoding="utf-8-sig") as file
    ):
        writer = csv.DictWriter(
            file,
            fieldnames=list(dict.fromkeys(k for r in records.values() for k in r)),
            delimiter=";",
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(records.values())


if __name__ == "__main__":
    with TemporaryDirectory() as folder, closing(Library(Path(folder))) as lib:
        run(lib)
