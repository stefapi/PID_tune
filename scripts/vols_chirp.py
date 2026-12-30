"""Comparer le suivi CHIRP et hors CHIRP sur les sept vols du manifeste."""

import argparse
import csv
import hashlib
import subprocess
import sys
import urllib.request
from pathlib import Path

import numpy as np

N = 1024
AXES = ("roll", "pitch", "yaw")


def decode(path):
    cols = (
        ["time (us)", "flightModeFlags"]
        + [
            f"{field}[{i}]"
            for field in ("setpoint", "gyroADC", "axisF", "axisP", "axisI", "debug")
            for i in range(3)
        ]
        + ["setpoint[3]"]
    )
    with subprocess.Popen(
        ["blackbox_decode", "--stdout", "--unit-flags", "raw", path],
        stdout=subprocess.PIPE,
    ) as proc:
        names = proc.stdout.readline().decode().strip().split(", ")
        data = np.loadtxt(
            proc.stdout, usecols=list(map(names.index, cols)), delimiter=","
        )
        if proc.wait():
            raise RuntimeError(path)
    return data


def spectra(x, starts, axis):
    cols = [2 + axis, 5 + axis, 8 + axis]
    frames = x[starts[:, None] + np.arange(N), :][:, :, cols]
    frames[:, :, :2] /= 10  # haute résolution sur les sept vols
    return np.fft.rfft(frames * np.hanning(N)[None, :, None], axis=1).transpose(2, 0, 1)


def transfer(r, y):
    cross = (r.conj() * y).sum(0)
    power = (abs(r) ** 2).sum(0)
    return cross / np.maximum(power, 1e-20), abs(cross) ** 2 / np.maximum(
        power * (abs(y) ** 2).sum(0), 1e-20
    )


def analyze(path, x):
    header = path.read_bytes()[:8000].decode("ascii", errors="ignore").splitlines()
    t = (x[:, 0] - x[0, 0]) / 1e6
    dt = np.diff(t)
    period = np.median(dt)
    assert np.all(dt > 0) and "H blackbox_high_resolution:1" in header
    flags = x[:, 1].astype(np.int64)
    active = (flags & 64) != 0
    chunks = np.split(np.arange(len(t)), np.flatnonzero(np.diff(active)) + 1)
    sweeps = [[] for _ in AXES]
    free = []
    fs = 1 / dt[dt < 1.5 * period].mean()
    freq = np.fft.rfftfreq(N, 1 / fs)
    band = (freq >= 5) & (freq <= 100)
    for indices in chunks:
        start, stop = indices[0], indices[-1] + 1
        chirp = active[start]
        trim = 0 if chirp else round(fs)
        windows = np.arange(start + trim, stop - trim - N + 1, N // 2)
        windows = windows[
            (t[windows + N - 1] - t[windows]) < (N - 1) / fs + 0.5 * period
        ]
        if chirp:
            axis = np.argmax(x[start:stop, 2:5].std(0))
            assert x[start:stop, 17].max() > 30000 and len(windows)
            sweeps[axis].append(windows)
        elif len(windows):
            # Mode armé, pas d'ANGLE/HORIZON, pas de phase CHIRP résiduelle.
            valid = ((flags & 7) == 1) & (x[:, 17] == 0) & (x[:, 20] > 50)
            free.extend(windows[valid[windows[:, None] + np.arange(N)].all(1)])
    assert all(len(s) == 2 for s in sweeps)
    for i, axis in enumerate(AXES):
        refs = [transfer(*spectra(x, w, i)[:2]) for w in sweeps[i]]
        ref = (refs[0][0] + refs[1][0]) / 2
        repeated = abs(refs[0][0] - refs[1][0]) <= 0.15 * abs(ref)
        ref_ok = repeated & (refs[0][1] >= 0.8) & (refs[1][1] >= 0.8)
        r, y, ff = spectra(x, np.array(free), i)
        a = x[np.array(free)[:, None] + np.arange(N)]
        moderate = (
            (np.abs(a[:, :, 2:5]).max((1, 2)) < 4000)
            & (a[:, :, 20].min(1) > 120)
            & (a[:, :, 20].max(1) < 450)
            & (a[:, :, 2 + i].std(1) > 60)
        )
        for selection, mask in [
            ("all", np.ones(len(free), bool)),
            ("moderate", moderate),
        ]:
            if mask.sum() < 12:
                continue
            yield from compare(
                path,
                axis,
                header,
                t,
                active,
                fs,
                freq,
                band,
                ref,
                ref_ok,
                selection,
                r[mask],
                y[mask],
                ff[mask],
            )


def compare(
    path, axis, header, t, active, fs, freq, band, ref, ref_ok, selection, r, y, ff
):
    i = AXES.index(axis)
    h, coh = transfer(r, y)
    votes = []
    for a, b in zip(np.array_split(r, 4), np.array_split(y, 4)):
        z, c = transfer(a, b)
        votes.append((c >= 0.7) & (abs(z - h) <= 0.15 * abs(h)))
    keep = band & ref_ok & (coh >= 0.8) & (np.sum(votes, axis=0) >= 3)
    p, integral = [
        int(v)
        for v in next(line for line in header if line.startswith("H " + axis + "PID:"))
        .split(":")[1]
        .split(",")[:2]
    ]
    s = 2j * np.pi * freq
    inv_pi = s / (0.032029 * p * s + 0.244381 * integral * (2.5 if i == 2 else 1))
    corrected, _ = transfer(r + ff * inv_pi, y)

    def error(z):
        return (
            round(np.median(abs(z[keep] / ref[keep] - 1)) * 100, 2)
            if keep.any()
            else ""
        )

    yield [
        path.name,
        axis,
        round(t[-1], 2),
        round(active.sum() / fs, 2),
        round(fs, 1),
        selection,
        len(r),
        int(keep.sum()),
        error(h),
        error(corrected),
        " ".join(f"{v:.1f}" for v in freq[keep]),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parents[1] / "data/blackbox/chirp",
        help="Dossier des vols (par défaut data/blackbox/chirp)",
    )
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    args.folder.mkdir(exist_ok=True, parents=True)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "file",
            "axis",
            "total_s",
            "chirp_s",
            "fs_hz",
            "selection",
            "windows",
            "bins",
            "error_pct",
            "corrected_pct",
            "frequencies_hz",
        ]
    )
    for line in (
        (Path(__file__).resolve().parents[1] / "data/blackbox/vols_chirp.sha256")
        .read_text()
        .splitlines()
    ):
        sha, url = line.split()
        path = args.folder / url.split("/")[-1]
        if args.download and not path.exists():
            with urllib.request.urlopen(url, timeout=90) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != sha:
                raise ValueError(url)
            path.write_bytes(data)
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            raise ValueError(path)
        writer.writerows(analyze(path, decode(path)))


if __name__ == "__main__":
    main()
