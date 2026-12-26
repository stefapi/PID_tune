"""Étude exploratoire des arrêts de consigne des sept vols, sans inférence causale."""
from pathlib import Path
import numpy as np
from scipy.optimize import linear_sum_assignment
from vols_chirp import decode

ROOT = Path(__file__).resolve().parents[1]
AXES = ('Roulis', 'Tangage', 'Lacet')


def events(x):
    t = (x[:, 0] - x[0, 0]) / 1e6
    # Bit ARM seul parmi ARM, ANGLE, HORIZON et CHIRP. Phase CHIRP nulle.
    valid = ((x[:, 1].astype(int) & 71) == 1) & (x[:, 17] == 0)
    result = []
    for axis in range(3):
        v = x[:, 2+axis]/10
        last = -1
        for k in np.flatnonzero(np.diff((abs(v) <= 40).astype(int)) == 1)+1:
            if t[k]-last < .25:
                continue
            i, j, m = np.searchsorted(t, t[k]+np.array([-.15, .06, .15]))
            if i == 0 or m >= len(t) or not valid[i:m].all() or np.diff(t[i:m]).max() > .001:
                continue
            if abs(v[k:j]).max() > 40:
                continue
            peak = i+np.argmax(abs(v[i:k]))
            if abs(v[peak]) < 150 or np.any(v[peak:k]*np.sign(v[peak]) < -40):
                continue
            last = t[k]
            result.append((axis, np.sign(v[peak]), abs(v[peak]), (t[k]-t[peak])*1000,
                           x[i:k, 20].mean()/10, t[k], x[i:m, 20].min()/10))
    return np.array(result).reshape(-1, 7)


def match(a, b, scale=1):
    dist = abs(a[:, None, :5]-b[None, :, :5])
    mag = dist[:, :, 2]/np.maximum(a[:, None, 2], b[None, :, 2])/(.2*scale)
    dur = dist[:, :, 3]/(30*scale)
    thr = dist[:, :, 4]/(10*scale)
    mask = (dist[:, :, :2].sum(2) == 0) & (mag <= 1) & (dur <= 1) & (thr <= 1)
    pairs = linear_sum_assignment(np.where(mask, mag+dur+thr, 1e6))
    return [(a[i], b[j]) for i, j in zip(*pairs) if mask[i, j]]


def graph(x, event, label):
    axis, sign, peak, duration, gas, stamp, _ = event
    axis = int(axis)
    t = (x[:, 0]-x[0, 0])/1e6
    sl = slice(*np.searchsorted(t, [stamp-.15, stamp+.15]))
    ms = (t[sl]-stamp)*1000
    curves = ''
    for col, color in [(2+axis, '#596982'), (5+axis, '#00786e')]:
        pts = ' '.join(f'{330+1.8*u:.1f},{190-.19*y:.1f}' for u, y in zip(ms, x[sl, col]/10))
        curves += f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2.4"/>'
    return f'''<section><b>{label} · {stamp:.3f} s</b>
    <p>Pic {sign*peak:.0f} °/s · retour en {duration:.0f} ms · gaz moyens {gas:.1f} %</p>
    <svg viewBox="0 0 620 395" role="img" aria-label="Consigne et gyroscope en degrés par seconde">
    <path d="M60 57H600 M60 190H600 M60 323H600 M330 20V350" stroke="#bcc7d4" fill="none"/>
    <text x="5" y="61">700</text><text x="30" y="195">0</text><text x="4" y="328">−700</text>
    <text x="55" y="375">−150 ms</text><text x="315" y="375">0</text>
    <text x="525" y="375">+150 ms</text>{curves}</svg></section>'''


def main():
    data = {}
    counts = []
    for path in sorted((ROOT/'data/blackbox/chirp').glob('*.bbl')):
        x = decode(path)
        a = events(x)
        counts.append([path.name, len(a), (a[:, 6] > 5).sum()])
        if 'mini_' in path.name:
            data[path.stem] = (a, x[:, :8].copy())
    print(counts)
    cards = []
    for first, (a, x) in data.items():
        for second, (b, y) in data.items():
            if first >= second or first.split('_')[1] != second.split('_')[1]:
                continue
            pairs = match(a, b)
            print(first, second, len(pairs), len(match(a, b, .5)))
            for u, v in pairs:
                title = f'{AXES[int(u[0])]} · {first} / {second}'
                cards.append(f'<article><h2>{title}</h2><div>{graph(x,u,"A")}{graph(y,v,"B")}</div></article>')
    page = '''<!doctype html><html lang="fr"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>Comparaison des arrêts</title>
    <style>body{font:16px/1.5 system-ui;color:#17283f;background:#f0f4f7;margin:4% auto;padding:0 3%;max-width:1180px}
    h1{letter-spacing:-.04em}h2{font-size:17px;overflow-wrap:anywhere}section{background:white;border-radius:12px;padding:18px;min-width:0}
    p{margin:5px 0 12px}div{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr));gap:16px}
    select{font:inherit;width:100%;padding:10px;border:1px solid #8797aa;border-radius:8px}article{margin-top:24px}
    text{fill:#56657a;font-size:16px}svg{width:100%}strong{color:#00786e}span{color:#596982;font-weight:bold}</style>
    <h1>Comparer deux arrêts de rotation</h1>
    <p>Les courbes sont alignées sur le retour de la <span>consigne</span> sous 40 °/s en valeur absolue.
    Le <strong>gyroscope</strong> mesure la rotation réelle. Les temps sont relatifs au début de chaque log.</p>
    <label for="pair">Paire candidate</label><select id="pair"></select>''' + ''.join(cards) + '''
    <p>Essai exploratoire sur vols réels. Appariement par axe, sens, amplitude, temps de retour et gaz moyens.
    Les autres axes et les marges moteur restent à vérifier. Les écarts ne prouvent pas l’effet d’un réglage.</p>
    <script>const rows=[...document.querySelectorAll('article')], s=document.querySelector('select');
    rows.forEach((r,i)=>s.add(new Option((i+1)+' / '+rows.length+' · '+r.querySelector('h2').textContent,i)));
    function show(){rows.forEach((r,i)=>r.hidden=i!==s.selectedIndex)}
    s.onchange=show;show()</script></html>'''
    Path(__file__).with_name('arrets_v1.html').write_text(page, encoding='utf8')


if __name__ == '__main__':
    main()
