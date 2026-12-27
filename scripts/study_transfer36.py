"""V36. Shared motor dynamics and offline reconstruction on the PID clock."""

import csv

import numpy as np
from study_closed_loop import AOS
from study_quad import AXES, ROOT, load
from temporal_notches import replay
from vibration import fft

FILES = ("motor_transfer36", "filter_transfer36")
BANDS = ((5, 60), (60, 300), (300, 600))
TAU, DELAY = (
    a.ravel() for a in np.meshgrid(np.arange(1, 81), np.arange(0, 6.01, 0.125))
)


def sinc2(x):
    """Half-sample interpolation with reflected boundaries, offline only."""
    t = np.arange(16) - 7.5
    kernel = np.sinc(t) * np.kaiser(16, 7)
    pad = np.pad(x, [(0, 0)] * (x.ndim - 1) + [(7, 8)], mode="reflect")
    out = np.empty((*x.shape[:-1], 2 * x.shape[-1]))
    out[..., ::2] = x
    out[..., 1::2] = np.lib.stride_tricks.sliding_window_view(pad, 16, axis=-1) @ (
        kernel / kernel.sum()
    )
    return out


def moments(f, b):
    hz = np.fft.rfftfreq(b.shape[-1], 1 / f.rate)
    u = fft(b[6:10])
    y = fft(b[10:14]) * 100 / (60 * f.ctrl.pairs)
    for lo, hi in BANDS:
        keep = (hz > lo) & (hz <= hi)
        x, z = u[..., keep], y[..., keep]
        energy = np.sum(abs(z) ** 2)
        if energy <= 0 or not x.any():
            raise ValueError("unexcited motor band")
        yield (
            hz[keep],
            (abs(x) ** 2).sum((0, 1)) / energy,
            (x * z.conj()).sum((0, 1)) / energy,
        )


def response(hz, tau, delay):
    s = 2j * np.pi * hz / 1000
    return np.exp(-s * delay) / (1 + s * tau)


def fit(sources):
    # Each source and each requested band has the same normalized error weight.
    square, cross = 0, 0
    for hz, xx, xy in sources:
        h = response(hz, TAU[:, None], DELAY[:, None])
        square += abs(h) ** 2 @ xx
        cross += (h @ xy).real
    gain = np.maximum(0, cross) / square
    i = np.argmax(gain * cross)
    if gain[i] <= 0:
        raise ValueError("no positive motor gain")
    return TAU[i], DELAY[i], gain[i]


def error(target, params):
    hz, xx, xy = target
    tau, delay, gain = params
    h = gain * response(hz, tau, delay)
    return 100 * np.sqrt(max(0, 1 + abs(h) ** 2 @ xx - 2 * (h @ xy).real))


def motor_rows(train, test):
    for name, bands in test.items():
        others = [n for n in train if n in AOS and n != name] if name in AOS else []
        models = {"low": fit(train[name][:1]), "wide": fit(train[name])}
        if others:
            models["shared"] = fit([band for n in others for band in train[n]])
            for n in others:
                models[n] = fit(train[n])
        for method, p in models.items():
            yield dict(
                flight=name,
                model=method,
                tau_ms=p[0],
                delay_ms=p[1],
                hz_per_pct=p[2],
                **{
                    f"error_{hi}": error(b, p)
                    for (_, hi), b in zip(BANDS, bands, strict=True)
                },
            )


def filter_rows(f, b):
    hz = np.fft.rfftfreq(128, 1 / f.rate)

    def spectrum(x):
        return abs(fft(x.reshape(*x.shape[:-1], -1, 128)))[:, :, 1:]

    actual = spectrum(b[21:24])
    linear = spectrum(replay(f, b)[1])
    compensated = spectrum(replay(f, b, sinc2)[1])
    for j, axis in enumerate(AXES):
        for lo, hi in BANDS[1:]:
            use = (hz > lo) & (hz <= hi)
            obs = actual[j, ..., use]
            row = {"flight": f.name, "axis": axis, "high": hi}
            for key, source in (("linear", linear), ("sinc", compensated)):
                row[key] = (
                    100
                    * np.linalg.norm(source[j, ..., use] - obs)
                    / np.linalg.norm(obs)
                )
            yield row


def study():
    train, test, filters = {}, {}, []
    for f in load(battery=True, unfiltered=True):
        mask = f.groups % 5 < 3
        train[f.name] = list(moments(f, f.b[:, mask]))
        test[f.name] = list(moments(f, f.b[:, ~mask]))
        filters.extend(filter_rows(f, f.b[:, ~mask]))
    return list(motor_rows(train, test)), filters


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
