"""V34. Conditional rotor identification and blockwise notch reconstruction."""

import numpy as np
from observer import project


def fft(x):
    return np.fft.rfft((x - x.mean(-1, keepdims=True)) * np.hanning(x.shape[-1]))


def residual_model(x, y, train):
    """Scale and fit complex ridge regressions on training windows only."""
    a = x[:, train].transpose(2, 1, 0)
    scale = np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-10)
    a = a / scale
    ah = a.conj().swapaxes(1, 2)
    beta = np.linalg.solve(
        ah @ a + 0.02 * np.eye(len(x)), ah @ y[:, train].transpose(2, 1, 0)
    )
    return (x.transpose(2, 1, 0) / scale @ beta).transpose(2, 1, 0)


def identify(f, signs, train):
    b = f.b
    hz = np.fft.rfftfreq(b.shape[-1], 1 / f.rate)
    keep = (hz >= 5) & (hz <= 600)

    def spectrum(x):
        return fft(x)[..., keep]

    pilot = spectrum(b[14:17])
    speed = b[10:14] * 100 / (60 * f.ctrl.pairs)
    rotor = spectrum(project(signs, speed**2))
    gyro = spectrum(b[-3:])
    y = gyro - residual_model(pilot, gyro, train)
    x = rotor - residual_model(pilot, rotor, train)
    pred = residual_model(x, y, train)
    # Negative control: permute entire windows within each split independently.
    shifted = x.copy()
    for mask in (train, ~train):
        shifted[:, mask] = np.roll(x[:, mask], mask.sum() // 2, axis=1)
    control = residual_model(shifted, y, train)
    test = y[:, ~train]
    return hz[keep], tuple(
        (abs(v) ** 2).sum(1)
        for v in (test, test - pred[:, ~train], test - control[:, ~train])
    )


def notch(hz, center, q, rate):
    """Unit DC gain digital biquad. Last dimension is frequency."""
    if (
        q <= 0
        or np.any(np.asarray(center) <= 0)
        or np.any(np.asarray(center) >= rate / 2)
    ):
        raise ValueError("invalid notch")
    w = 2 * np.pi * np.asarray(center)[..., None] / rate
    z = np.exp(-2j * np.pi * hz / rate)
    num = 1 - 2 * np.cos(w) * z + z * z
    return num / (num + np.sin(w) / (2 * q) * (1 - z * z))


def rpm_response(hz, speed, h, rate):
    out = np.ones((*speed.shape[1:], len(hz)), complex)
    low = float(h["rpm_filter_min_hz"])
    fade = float(h["rpm_filter_fade_range_hz"])
    weights = np.array(h["rpm_filter_weights"].split(","), float) / 100
    for i in range(int(h["rpm_filter_harmonics"])):
        for motor in speed:
            center = np.clip(motor * (i + 1), low, 0.48 * rate)
            weight = weights[i] * (np.clip((center - low) / fade, 0, 1) if fade else 1)
            out *= 1 + weight[..., None] * (
                notch(hz, center, float(h["rpm_filter_q"]) / 100, rate) - 1
            )
    return out


def dynamic_response(hz, amplitude, h, rate):
    # Previous non-overlapping frame only. Restart for each 1024-sample window.
    valid = (hz >= int(h["dyn_notch_min_hz"])) & (hz <= int(h["dyn_notch_max_hz"]))
    if not valid.any():
        raise ValueError("dynamic notch outside log band")
    a = amplitude[..., :-1, :]
    peaks = valid & (a > np.roll(a, 1, -1)) & (a >= np.roll(a, -1, -1))
    score = np.where(peaks, a, 0)
    threshold = 2 * np.median(a[..., valid], axis=-1)
    response = np.ones_like(amplitude, dtype=complex)
    tracks = []
    for _ in range(int(h["dyn_notch_count"])):
        j = score.argmax(-1)
        active = score.max(-1) > threshold
        center = np.where(active, hz[j], hz[valid][0])
        stage = notch(hz, center, float(h["dyn_notch_q"]) / 100, rate)
        response[..., 1:, :] *= np.where(active[..., None], stage, 1)
        tracks.append(np.where(active, center, 0))
        score = np.where(abs(hz - center[..., None]) > 2 * (hz[1] - hz[0]), score, 0)
    return response, tracks


def replay(f, b):
    h = f.h
    rate = 1 / f.ctrl.dt
    frame = 128
    hz = np.fft.rfftfreq(frame, 1 / f.rate)

    def blocks(a):
        return a.reshape(*a.shape[:-1], -1, frame)

    speed = b[10:14] * 100 / (60 * f.ctrl.pairs)
    alpha = 1 / (1 + f.rate / (2 * np.pi * float(h["rpm_filter_lpf_hz"])))
    for k in range(1, speed.shape[-1]):
        speed[..., k] = alpha * speed[..., k] + (1 - alpha) * speed[..., k - 1]
    rpm = rpm_response(hz, blocks(speed).mean(-1), h, rate)
    raw = abs(fft(blocks(b[-3:])))
    measured = abs(fft(blocks(b[21:24])))
    after = raw * abs(rpm)
    dyn, tracks = dynamic_response(hz, after, h, rate)
    shift = raw.shape[1] // 2
    rpm_control = raw * np.roll(abs(rpm), shift, axis=0)
    dyn_control = after * np.roll(abs(dyn), shift, axis=1)
    # Ignore initialization. Keep frame-level amplitudes for paired scoring.
    return (
        hz,
        tuple(
            x[:, :, 1:]
            for x in (raw, after, after * abs(dyn), measured, rpm_control, dyn_control)
        ),
        tracks,
    )


def power_pair(hz, frames):
    keep = (hz > 60) & (hz <= 600)
    return hz[keep], np.stack([(x[..., keep] ** 2).sum((1, 2)) for x in frames[2:4]])


def vibration_cost(power, base, pid, current, new):
    """P+D effort for the same vibration, using reconstructed and recorded gyro."""
    hz, energy = power
    rate = current.d.rate
    diff = rate * (1 - np.exp(-2j * np.pi * hz / rate))

    def path(values, filters):
        return 0.032029 * values[:, 0, None] + 0.000529 * values[
            :, 2, None
        ] * diff * filters.d.transfer(hz)

    old = path(base, current)
    changed = path(pid, new) * current.relative(new, hz)[0]
    ratio = (energy * abs(changed) ** 2).sum(-1) / np.maximum(
        (energy * abs(old) ** 2).sum(-1), 1e-12
    )
    return 100 * (np.sqrt(ratio) - 1)
