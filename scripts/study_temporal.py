"""V14. Matched comparisons on disjoint groups and complete compatible flights."""

import csv
import sys

import numpy as np
from study_multiflight import compatible, load
from temporal import train


def metrics(y, p):
    error = p - y
    return {
        "relative": 100 * np.linalg.norm(error) / np.linalg.norm(y),
        "rmse": np.sqrt(np.mean(error**2)),
        "mae": np.mean(abs(error)),
        "correlation": np.corrcoef(y.ravel(), p.ravel())[0, 1],
    }


def study():
    flights, sessions = load(channels=("vbatLatest",))
    for src in flights:
        p = src.profile
        fit = train(src, sessions[p.name])
        for dst in flights:
            same = src is dst
            if not same and not compatible(p, dst.profile):
                continue
            b = dst.blocks[:, dst.groups % 5 >= 3] if same else dst.blocks
            y, predictions, wash, levels = fit.predict(b)
            rms = np.sqrt(np.mean((y - predictions["v13"]) ** 2, axis=1))
            for subset, mask in (("all", np.ones(len(y), bool)), ("recovery", wash)):
                if not mask.any():
                    continue
                for name, pred in predictions.items():
                    yield {
                        "source": p.name,
                        "target": dst.profile.name,
                        "axis": p.axis,
                        "split": "groups" if same else "flight",
                        "subset": subset,
                        "variant": name,
                        "windows": int(mask.sum()),
                        "context_mae": np.mean(abs(rms[mask] - levels[0][mask])),
                        "wake_mae": np.mean(abs(rms[mask] - levels[1][mask])),
                        **metrics(y[mask], pred[mask]),
                    }


if __name__ == "__main__":
    rows = list(study())
    w = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow(
            {k: round(float(v), 6) if isinstance(v, float) else v for k, v in r.items()}
        )
