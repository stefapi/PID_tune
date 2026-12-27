"""Reproduce the V14 time trace for the strongest rotor recovery in the first pair."""

import numpy as np
from study_multiflight import compatible, load
from temporal import design, train


def plot():
    flights, sessions = load(channels=("vbatLatest",))
    src, dst = next(
        (a, b)
        for a in flights
        for b in flights
        if a.profile.axis == "pitch" and compatible(a.profile, b.profile)
    )
    fit = train(src, sessions[src.profile.name])
    b = dst.blocks
    y, pred, _, _ = fit.predict(b)
    m = fit.regimes.global_body.model
    _, wash = design(b, m.rate, m.signs, fit.voltage)
    n = b.shape[-1]
    i = np.argmax(wash[:, n // 4 : 3 * n // 4].max(1))
    signals = [y[i], pred["v13"][i], pred["v14"][i]]
    limit = 100 * np.ceil(np.max(np.abs(signals)) / 100)
    t = 1000 * np.arange(len(y[i])) / dst.profile.rate
    yield '<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="460" viewBox="0 0 1000 460">'
    yield '<rect width="100%" height="100%" fill="#fafbff"/><g font-family="sans-serif" fill="#162844">'
    yield '<text x="70" y="35" font-size="22" font-weight="bold">Accélération en tangage · 5–45 Hz · °/s²</text>'
    yield f'<text x="70" y="60" font-size="14">Source {src.profile.name} · Cible {dst.profile.name} · Fenêtre {i + 1}</text>'
    for v in np.linspace(-limit, limit, 5):
        h = 250 - v / limit * 140
        yield f'<path d="M75 {h}H975" stroke="#cdd5e3"/><text x="65" y="{h + 5}" font-size="14" text-anchor="end">{v:g}</text>'
    for tick in range(0, int(t[-1]) + 1, 50):
        x = 75 + 900 * tick / t[-1]
        yield f'<text x="{x}" y="412" text-anchor="middle" font-size="14">{tick}</text>'
    yield '<text x="510" y="444" text-anchor="middle" font-size="14">Temps depuis le début de la portion centrale (ms)</text>'
    for j, (label, color, values) in enumerate(
        zip(
            ("Gyroscope dérivé", "V13", "V14"),
            ("#132b4e", "#cc5800", "#007d78"),
            signals,
            strict=True,
        )
    ):
        points = " ".join(
            f"{75 + 900 * a / t[-1]:.2f},{250 - 140 * v / limit:.2f}"
            for a, v in zip(t, values, strict=True)
        )
        dash = 'stroke-dasharray="6 4"' if j == 2 else ""
        yield f'<text x="{75 + j * 190}" y="89" font-size="16" font-weight="bold" fill="{color}">{label}</text><polyline points="{points}" fill="none" stroke="{color}" stroke-width="2.5" {dash}/>'
    yield "</g></svg>"


if __name__ == "__main__":
    print("\n".join(plot()))
