"""Research bench only. Estimate on free flight, score against reserved sweeps."""

import csv
import sys
from contextlib import closing
from pathlib import Path

import numpy as np

from pid_tune.analysis import chirp
from pid_tune.analysis.explorer import Traces
from pid_tune.analysis.response import welch
from pid_tune.blackbox.settings import AXES
from pid_tune.importer import Library

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("setpoint", "gyroADC", "axisP", "axisI", "axisD", "axisF")
AOS = ("20250907_aosmini_00.bbl", "20250918_aosmini_00.bbl", "20250918_aosmini_01.bbl")


def ratio(a, b):
    return np.divide(
        a, b, out=np.full_like(a, np.nan, dtype=complex), where=abs(b) > 1e-12
    )


def project(ref, signal):
    return ratio((ref.conj() * signal).sum(0), (abs(ref) ** 2).sum(0))


def moments(fft):
    r, y, p, i, d, f = fft
    u = p + i + d + f
    h, ap, ai, ad, af = (project(r, x) for x in (y, p, i, d, f))
    g = ratio(h, ap + ai + ad + af)
    coherence = abs(project(r, u) * project(u, r))
    return np.array([h, ap, ai, ad, af]), g, project(u, y), coherence


def predict(terms, scale):
    """CHIRP path with no reference feedforward, D on measurement."""
    h, p, i, d, f = terms
    kp, ki, kd = scale
    c = kp * p + ki * i
    return ratio(h * c, (1 - h) * (p + i + f + (1 - kd) * d) + h * c)


def fit_plant(freq, terms, weights):
    """Fit one integrator, motor lag and pure delay to reference cross moments."""
    h, p, i, d, f = terms
    u = p + i + d + f
    mask = (freq >= 5) & (freq <= 30) & np.isfinite(u + h) & (weights > 0)
    if mask.sum() < 4:
        return None
    s = 2j * np.pi * freq[mask]
    # Solve the real, positive gain analytically for each pair of time constants.
    lag, delay = np.meshgrid(np.arange(1, 21) * 0.001, np.arange(0, 21) * 0.0005)
    basis = np.exp(-delay.ravel()[:, None] * s) / (1 + lag.ravel()[:, None] * s)
    x = basis * u[mask] * weights[mask]
    y = s * h[mask] * weights[mask]
    power = (abs(x) ** 2).sum(1)
    k = (x.conj() * y).real.sum(1) / np.maximum(power, 1e-20)
    loss = np.sum(abs(y - k[:, None] * x) ** 2, axis=1)
    loss[k <= 0] = np.inf
    if not np.isfinite(loss).any():
        return None
    best = loss.argmin()
    return k[best], lag.ravel()[best], delay.ravel()[best]


def plant(freq, params):
    k, lag, delay = params
    s = 2j * np.pi * freq
    return ratio(k * np.exp(-delay * s), s * (1 + lag * s))


def close_loop(g, controller, scale):
    p, i, d = controller
    kp, ki, kd = scale
    c = kp * p + ki * i
    return ratio(g * c, 1 + g * (c + kd * d))


def transform(samples, starts, n):
    idx = starts[:, None] + np.arange(n)
    return np.stack([np.fft.rfft(x[idx] * np.hanning(n)) for x in samples])


def free(data, samples):
    s = data.session
    valid = (data.values["motorMargin"] > 0) & np.isfinite(samples).all(0)
    pairs = np.zeros(len(valid) - 1, bool)
    for a, b in s["free_flight_ranges"]:
        if b > a + 1:
            pairs[a : b - 1] = True
    for q in chirp.candidates(s):
        if pairs[q["start"] : q["end"] - 1].any():
            raise ValueError("Le vol libre recouvre un balayage")
    pairs &= valid[1:] & valid[:-1]
    sp = welch(
        data.time.astype(np.int64), samples[0], samples[1], pairs, s["measured_hz"]
    )
    fft = transform(samples, sp.starts, sp.size)
    terms, g, direct, coh = moments(fft)
    r, y, p, i, d, _ = fft
    controller = (project(r - y, p), project(r - y, i), -project(y, d))
    params = fit_plant(sp.frequency, terms, np.sqrt(sp.input_psd))
    votes = np.zeros(len(g), int)
    for block in np.array_split(fft, 4, axis=1):
        if block.shape[1] < 2:
            continue
        _, local, _, quality = moments(block)
        votes += (quality >= 0.5) & (abs(local - g) <= 0.25 * abs(g))
    band = (sp.frequency >= 5) & (sp.frequency <= 100)
    exploratory = (
        band
        & (sp.input_psd >= max(1e-12, 1e-5 * sp.input_psd.max()))
        & (sp.raw_coherence >= 0.8)
        & (coh >= 0.5)
        & (len(sp.starts) >= 12)
    )
    strict = exploratory & sp.accepted & (votes >= 3)
    return {
        "controller": controller,
        "params": params,
        "windows": len(sp.starts),
        "terms": terms,
        "g": g,
        "direct": direct,
        "freq": sp.frequency,
        "exploratory": exploratory,
        "strict": strict,
    }


def reference(sweeps, samples):
    ref = chirp.combine(sweeps)
    if ref is None or len(sweeps) != 2:
        raise ValueError("Deux balayages concordants nécessaires")
    h = ref.curve.transfer
    a, b = [moments(transform(samples, q.starts, q.size))[1] for q in sweeps]
    avg = (a + b) / 2
    g = np.where(np.isfinite(h) & (abs(a - b) <= 0.15 * abs(avg)), avg, np.nan)
    return h, g


def error(model, ref, mask):
    if not mask.any():
        return ""
    return round(float(100 * np.median(abs(model[mask] / ref[mask] - 1))), 2)


def delta_score(a, b, base, predicted, paired):
    # Both CHIRPs are held out. Zero predicted change scores 100%.
    valid = paired & np.isfinite(a)
    delta = (b - a)[valid]
    norm = np.linalg.norm(delta)
    if norm < 1e-9:
        return ""
    return round(
        float(100 * np.linalg.norm((predicted - base)[valid] - delta) / norm), 2
    )


def score(a, b, mode):
    x, y = a["fit"], b["ref"]
    pid = tuple(j / i for i, j in zip(a["pid"], b["pid"], strict=True))
    predicted = predict(x["terms"], pid)
    base = x["terms"][0]
    h, g = y
    valid = x[mode] if mode != "structured" else (x["freq"] >= 5) & (x["freq"] <= 60)
    if not np.allclose(x["freq"], b["fit"]["freq"], rtol=0.0002):
        raise ValueError("Grilles de fréquence incompatibles")
    if mode == "structured":
        model = (
            plant(x["freq"], x["params"]) if x["params"] else np.full_like(base, np.nan)
        )
        base = close_loop(model, x["controller"], (1, 1, 1))
        predicted = close_loop(model, x["controller"], pid)
    else:
        model = x["g"]
    common = (
        valid
        & np.isfinite(g)
        & (abs(g) > 1e-9)
        & np.isfinite(model)
        & np.isfinite(x["direct"])
    )
    paired = (
        valid
        & np.isfinite(h)
        & (abs(h) > 1e-9)
        & np.isfinite(predicted)
        & np.isfinite(base)
    )
    return {
        "source": a["name"],
        "target": b["name"],
        "axis": a["axis"],
        "mode": mode,
        "windows": x["windows"],
        "selected": int(valid.sum()),
        "plant_bins": int(common.sum()),
        "identified_pct": error(model, g, common),
        "model_k_lag_delay": " ".join(f"{z:.6g}" for z in x["params"])
        if x["params"] and mode == "structured"
        else "",
        "direct_pct": error(x["direct"], g, common),
        "tracking_bins": int(paired.sum()),
        "baseline_pct": error(base, h, paired),
        "simulation_pct": error(predicted, h, paired),
        "delta_bins": int((paired & np.isfinite(a["ref"][0])).sum()),
        "delta_error_pct": delta_score(a["ref"][0], h, base, predicted, paired),
        "bins_hz": " ".join(f"{f:.2f}" for f in x["freq"][paired]),
    }


def study():
    cache = ROOT / "build/closed-loop"
    records = {}
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            s = library.import_file(path)["sessions"][0]
            names = [f"{k}[{i}]" for i in range(3) for k in FIELDS]
            data = Traces(cache / s["arrow"], s, [*names, "motorMargin"])
            fits = {}
            for j, axis in enumerate(AXES):
                keys = [f"{k}[{j}]" for k in FIELDS]
                if not all(k in data.values for k in keys):
                    continue
                samples = np.stack([data.values[k] for k in keys]).astype(float)
                fits[axis] = (samples, free(data, samples))
            sweeps = chirp.analyze_session(cache, s)
            for axis, (samples, fit) in fits.items():
                values = s["parameters"][axis + "PID"]["value"]
                records[path.name, axis] = {
                    "name": path.name,
                    "axis": axis,
                    "fit": fit,
                    "pid": [values[k] for k in "PID"],
                    "ref": reference(
                        [q for q in sweeps if q.axis == axis and not q.reason], samples
                    ),
                }
    for (name, axis), a in records.items():
        targets = [name]
        if name in AOS and axis != "yaw":
            targets.extend(t for t in AOS if t != name)
        for t in targets:
            for mode in ("exploratory", "strict", "structured"):
                yield score(a, records[t, axis], mode)


if __name__ == "__main__":
    rows = list(study())
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
