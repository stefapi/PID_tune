"""V35. Paired block bootstrap on the frozen V34 candidate set."""

import numpy as np
from multiband import Experiment, summarize
from regimes import train
from vibration import fft, vibration_cost
from wideband import adjusted

DRAWS = 24


def resample(groups, rng):
    blocks = np.unique(groups)
    return np.concatenate(
        [np.flatnonzero(groups == g) for g in rng.choice(blocks, len(blocks))]
    )


def evaluate(f, b, current, options, subdivisions):
    bank = train(f, b)
    base = Experiment(bank, f.pid, f.pid, subdivisions)
    hz = np.fft.rfftfreq(b.shape[-1], 1 / f.rate)
    keep = (hz > 60) & (hz <= 600)
    power = hz[keep], (abs(fft(b[21:24])[..., keep]) ** 2).sum(1)[None]
    cache = {}
    scores = []
    for pid, new in options:
        if new.cutoffs not in cache:
            m = adjusted(bank, current, new)
            exp = Experiment(m, f.pid, f.pid, subdivisions)
            exp.base = base.base
            cache[new.cutoffs] = exp
        row = summarize([cache[new.cutoffs].evaluate(pid)])
        noise = vibration_cost(power, f.pid, pid, current, new).max()
        scores.append((row["worst"], noise, row["peak"], row["passes"]))
    return np.array(scores)


def events(scores):
    gain, noise, peak, passes = scores.T
    return np.column_stack(
        (
            gain > 0.1,
            gain < -0.1,
            noise > 1e-8,
            peak > 2,
            (passes == 1) & (noise <= 1e-8),
        )
    )


def probabilities(f, mask, current, options, rng, draws=DRAWS):
    b = f.b[:, mask]
    groups = f.groups[mask]
    samples = []
    for _ in range(draws):
        ix = resample(groups, rng)
        samples.append(evaluate(f, b[:, ix], current, options, 2))
    rates = np.mean([events(s) for s in samples], axis=0)
    return rates, np.quantile(np.stack(samples)[:, :, 0], [0.1, 0.5, 0.9], axis=0).T


def select(rates, intervals):
    # Keep an explicit abstention even if the relative winner has a poor score.
    if not len(rates):
        raise ValueError("empty candidate set")
    ranking = np.lexsort(
        (
            -intervals[:, 0],
            rates[:, 3],
            rates[:, 2],
            rates[:, 1],
            -rates[:, 0],
            -rates[:, 4],
        )
    )
    best = ranking[0]
    return best, bool(rates[best, 4] >= 0.8 and max(rates[best, 1:4]) <= 0.1)
