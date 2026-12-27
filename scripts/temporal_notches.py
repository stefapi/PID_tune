"""V35. Varying-coefficient direct form I on an interpolated PID clock."""

import numpy as np
from vibration import fft


def biquad(x, center, weight, q, rate):
    if q <= 0 or np.any(center <= 0) or np.any(center >= rate / 2):
        raise ValueError("invalid notch")
    omega = 2 * np.pi * center / rate
    a = np.sin(omega) / (2 * q)
    c = -2 * np.cos(omega)
    z = np.empty_like(x, dtype=float)
    x1 = x2 = y1 = y2 = x[..., 0]
    for k in range(x.shape[-1]):
        now = x[..., k]
        y = (now + x2 + c[..., k] * (x1 - y1) - (1 - a[..., k]) * y2) / (1 + a[..., k])
        z[..., k] = now + weight[..., k] * (y - now)
        x2, x1 = x1, now
        y2, y1 = y1, y
    return z


def upsample(x):
    out = np.empty((*x.shape[:-1], 2 * x.shape[-1]), float)
    out[..., ::2] = x
    out[..., 1:-1:2] = (x[..., :-1] + x[..., 1:]) / 2
    out[..., -1] = x[..., -1]
    return out


def smooth(x, cutoff, rate):
    a = 1 / (1 + rate / (2 * np.pi * cutoff))
    out = x.copy()
    for k in range(1, x.shape[-1]):
        out[..., k] = a * x[..., k] + (1 - a) * out[..., k - 1]
    return out


def rpm(f, b, interpolate=upsample):
    h = f.h
    rate = 1 / f.ctrl.dt
    if abs(rate / f.rate - 2) > 0.03:
        raise ValueError("expected two PID updates per logged sample")
    speed = smooth(
        interpolate(b[10:14]) * 100 / (60 * f.ctrl.pairs),
        float(h["rpm_filter_lpf_hz"]),
        rate,
    )
    x = interpolate(b[-3:])
    low = float(h["rpm_filter_min_hz"])
    fade = float(h["rpm_filter_fade_range_hz"])
    weights = np.array(h["rpm_filter_weights"].split(","), float) / 100
    for i in range(int(h["rpm_filter_harmonics"])):
        for motor in speed:
            center = np.clip(motor * (i + 1), low, 0.48 * rate)
            weight = weights[i] * (np.clip((center - low) / fade, 0, 1) if fade else 1)
            x = biquad(x, center, weight, float(h["rpm_filter_q"]) / 100, rate)
    return x


def tracks(x, h, rate):
    """Every 8 ms use only the last 64 ms and match peaks to existing slots."""
    n = 256
    hz = np.fft.rfftfreq(n, 1 / rate)
    keep = (hz >= int(h["dyn_notch_min_hz"])) & (hz <= int(h["dyn_notch_max_hz"]))
    count = int(h["dyn_notch_count"])
    if count not in (1, 2) or not keep.any():
        raise ValueError("unsupported dynamic notch")
    centers = np.full((count, *x.shape), hz[keep][0])
    weights = np.zeros_like(centers)
    last = centers[..., 0].copy()
    for t in range(n, x.shape[-1], 32):
        a = abs(fft(x[..., t - n : t]))
        peaks = keep & (a > np.roll(a, 1, -1)) & (a >= np.roll(a, -1, -1))
        score = np.where(peaks, a, 0)
        threshold = 2 * np.median(a[..., keep], axis=-1)
        selected = []
        for _ in range(count):
            strongest = hz[score.argmax(-1)]
            selected.append(np.where(score.max(-1) > threshold, strongest, 0))
            score = np.where(
                abs(hz - strongest[..., None]) > 2 * (hz[1] - hz[0]), score, 0
            )
        new = np.stack(selected)
        if count == 2:
            direct = np.where(new > 0, abs(new - last), 0).sum(0)
            reverse = np.where(new[::-1] > 0, abs(new[::-1] - last), 0).sum(0)
            new = np.where(reverse < direct, new[::-1], new)
        last = np.where(new > 0, new, last)
        centers[..., t : t + 32] = last[..., None]
        weights[..., t : t + 32] = (new > 0)[..., None]
    return smooth(centers, 15, rate), smooth(weights, 15, rate)


def replay(f, b, interpolate=upsample):
    filtered = rpm(f, b, interpolate)
    rate = 1 / f.ctrl.dt
    centers, weights = tracks(filtered, f.h, rate)
    y = filtered
    for c, w in zip(centers, weights, strict=True):
        y = biquad(y, c, w, float(f.h["dyn_notch_q"]) / 100, rate)
    return filtered[..., ::2], y[..., ::2]
