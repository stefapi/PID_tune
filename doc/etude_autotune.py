"""Banc hors ligne. Python + NumPy + SciPy. Aucune écriture sur le contrôleur."""
import argparse
import logging
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy import signal

FS, N = 1000, 512
ROOT = Path(__file__).resolve().parents[1]


def model(f, ff):
    """Modèle pédagogique discret à deux voies. Les gains sont sans unité."""
    q = np.exp(-2j * np.pi * f / FS)
    g = 0.1 * q**3 / (1 - 0.9*q)
    d = (1 - q) / (1 - 0.55*q)
    # Multiplier par (1-q) pour traiter la composante continue.
    pi = 2*(1 - q) + 0.03
    feedback = g * (pi + 2*d*(1 - q))
    tracking = g * (pi + ff*d*(1 - q)) / (1 - q + feedback)
    loop = np.full_like(feedback, np.nan)
    np.divide(feedback, 1 - q, out=loop, where=f != 0)
    return tracking, loop


def simulate(x, ff, noise):
    """Simulation causale, avec repos initial et bruit d'observation."""
    length = len(x) + 4096
    h, _ = model(np.fft.rfftfreq(length, 1/FS), ff)
    return np.fft.irfft(h*np.fft.rfft(x, length), length)[:len(x)] + noise


def equivalent_reference(x, ff):
    """Référence PI équivalente, en supposant la voie F connue exactement."""
    length = len(x) + 4096
    q = np.exp(-2j*np.pi*np.fft.rfftfreq(length, 1/FS)/FS)
    ratio = ff*(1-q)**2 / ((1-0.55*q)*(2*(1-q)+0.03))
    return np.fft.irfft((1+ratio)*np.fft.rfft(x, length), length)[:len(x)]


def estimate(x, y):
    def fft(a):
        frames = np.lib.stride_tricks.sliding_window_view(a, N)[::N//2]
        return np.fft.rfft(frames * np.hanning(N))
    a, b = fft(x), fft(y)
    xx = (abs(a)**2).sum(axis=0)
    yy = (abs(b)**2).sum(axis=0)
    xy = (a.conj()*b).sum(axis=0)
    h = np.divide(xy, xx, out=np.zeros_like(xy), where=xx >= 1e-20)
    coh = np.divide(abs(xy)**2, xx*yy, out=np.zeros_like(xx), where=xx*yy > 1e-30)
    return h, coh


def screen(x, y, h, coh):
    """Filtre expérimental, indépendant de la vérité terrain."""
    parts = [estimate(a, b) for a, b in zip(np.array_split(x, 4), np.array_split(y, 4))]
    stable = np.array([(c >= 0.7) & (abs(z-h) <= 0.15*abs(h)) for z, c in parts])
    return (coh >= 0.8) & (stable.sum(axis=0) >= 3)


def margin(f, loop, coh):
    valid = (f >= 2) & (coh >= 0.5) & np.isfinite(loop)
    mag = abs(loop)
    phase = np.full(f.shape, np.nan)
    phase[valid] = np.degrees(np.unwrap(np.angle(loop[valid])))
    idx = np.flatnonzero(valid[1:] & valid[:-1] & (mag[:-1] > 1) & (mag[1:] <= 1))
    if not len(idx):
        return np.nan, np.nan
    i = idx[0]
    t = (1-mag[i])/(mag[i+1]-mag[i])
    return f[i] + t*(f[i+1]-f[i]), 180 + phase[i] + t*(phase[i+1]-phase[i])


def stick(name):
    """Uniquement les deux exemples 3.1.5 du dépôt. Le manche sert de stimulus."""
    sys.path.insert(0, str(ROOT / 'pid_tune'))
    from orangebox import Parser
    raw = (ROOT / name).read_bytes()
    header = raw[:raw.index(b'\n')+1]
    with tempfile.NamedTemporaryFile() as tmp:
        tmp.write(header + max(raw.split(header), key=len))
        tmp.flush()
        parser = Parser.load(tmp.name)
        assert parser.field_names[11:15] == [f'rcCommand[{i}]' for i in range(4)]
        rows = np.array([(r.data[1], r.data[11], r.data[14])
                         for r in parser.frames() if len(r.data) >= 30], dtype=float)
    time = (rows[:, 0] - rows[0, 0])/1e6
    assert (np.diff(time) > 0).all()
    print(name, len(time), 'trames, gaz > 2200 :', (rows[:, 2] > 2200).sum())
    return np.interp(np.arange(0, time[-1], 1/FS), time, rows[:, 1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--logs', action='store_true', help='Ajouter les manches du dépôt')
    parser.add_argument('--export', type=Path, help='Dossier existant pour les séries de contrôle')
    args = parser.parse_args()
    rng = np.random.default_rng(42)
    f = np.fft.rfftfreq(N, 1/FS)
    fine = np.linspace(0.01, FS/2, 100000)
    _, loop = model(fine, 0)
    print('Boucle vraie (Hz, degrés)', np.round(margin(fine, loop, np.ones_like(fine)), 2))
    t = np.arange(60*FS)/FS
    white = rng.normal(size=t.size)
    cases = {'balayage': signal.chirp(t, 1, 60, 200, method='logarithmic'),
             'large': white,
             'doux': signal.sosfilt(signal.butter(4, 5, fs=FS, output='sos'), white)}
    if args.logs:
        for name in ['good_tune.BBL', 'stock_tune.BFL']:
            cases[name] = stick(name)
    print('cas FF | cohérence 5-100 | bins de référence | retenus | erreurs ≥ 10 % | fin bande Hz | croisement Hz | marge ° | marge PI corrigée °')
    for name, x in cases.items():
        x = (x - x.mean()) / x.std()
        noise = rng.normal(0, 0.03, len(x))
        for ff in ([0] if name == 'balayage' else [0, 2, 4]):
            y = simulate(x, ff, noise)
            h, coh = estimate(x, y)
            exact, _ = model(f, ff)
            band = (f >= 5) & (f <= 100)
            # Critère de vérification possible uniquement en simulation.
            ok = band & (coh >= 0.8) & (abs(h/exact - 1) < 0.1)
            kept = band & screen(x, y, h, coh)
            wrong = kept & ~ok
            prefix = np.cumprod(kept[band]).sum()
            end = f[band][prefix-1] if prefix else np.nan
            fc, pm = margin(f, h/(1-h), coh)
            ref = equivalent_reference(x, ff)
            hc, cc = estimate(ref, y)
            _, corrected = margin(f, hc/(1-hc), cc)
            assert np.allclose(simulate(ref, 0, noise), y, atol=1e-8)
            print(f'{name:16} {ff}  {coh[band].mean():.3f}  {ok.sum()}/{band.sum()}  {kept.sum()}  {wrong.sum()}  {end:.1f}  {fc:.2f}  {pm:.2f}  {corrected:.2f}')
            if args.export:
                np.column_stack((x, y)).astype('<f8').tofile(args.export / f'{name}-{ff}.bin')


if __name__ == '__main__':
    logging.basicConfig(level=logging.ERROR)
    main()
