"""Reproduce the V4 benchmark with V6 uncertainty weighting and block calibration."""

import argparse
import csv
import sys
from contextlib import closing
from dataclasses import dataclass

import numpy as np
from coupled import TERMS, VARIANTS, Fit, simulate
from propulsion import FIELDS
from study_coupled import ROOT, get_windows, mixer
from uncertainty import (
    Identification,
    adaptive_weights,
    amplitude,
    calibrate,
    evaluate,
    learn,
    residual,
    upper_bounds,
)

from pid_tune.analysis.explorer import Traces
from pid_tune.blackbox.settings import AXES
from pid_tune.importer import Library


@dataclass
class Record:
    name: str
    axis: str
    identity: tuple
    fit: Identification
    signs: np.ndarray
    bound: dict[str, np.ndarray] | None
    calibration: int
    blocks: np.ndarray
    groups: np.ndarray

    def score(self, target, mask):
        b = target.blocks[:, mask]
        v4, v6 = self.fit.errors(b)
        return dict(
            source=self.name,
            target=target.name,
            axis=self.axis,
            train=int((self.groups % 5 < 3).sum()),
            effective=self.fit.effective,
            calibration=self.calibration,
            v4=v4,
            v6=v6,
            **evaluate(self.fit, self.bound, b, target.groups[mask]),
        )

    def active(self):
        return self.blocks[0].std(1) >= 5

    def details(self):
        prediction = self.fit.predict(self.blocks)
        weights = adaptive_weights(prediction, self.fit.center)
        active = self.active()
        columns = {}
        for name, body in (("v4", self.fit.baseline), ("v6", self.fit.weighted)):
            columns[name + "_observed"] = amplitude(
                residual(body, self.blocks)[0], self.blocks.shape[-1]
            )
            if self.bound is not None:
                columns[name + "_upper"] = np.expm1(
                    upper_bounds(prediction, self.bound[name])[:, 1]
                )
        for i, g in enumerate(self.groups):
            role = (
                "train"
                if g % 5 < 3
                else "inactive"
                if not active[i]
                else "calibration"
                if g % 5 == 3
                else "test"
            )
            yield {
                "source": self.name,
                "axis": self.axis,
                "window": i,
                "block": g,
                "role": role,
                "weight": weights[i] if role == "train" else "",
                "predicted_rms": np.expm1(prediction[i]),
                **{
                    k: v[i]
                    for k, v in columns.items()
                    if not k.endswith("_upper") or role == "test"
                },
            }


def prepare_record(name, s, j, b, g):
    axis = AXES[j]
    active = b[0].std(1) >= 5
    training = g % 5 < 3
    validation = (g % 5 == 3) & active
    fit = learn(b[:, training], g[training], s, axis)
    signs = mixer(b[:, training])
    if not np.array_equal(fit.baseline.model.signs, signs[j]):
        raise ValueError("inconsistent mixer")
    bound = calibrate(fit, b[:, validation], g[validation])
    return Record(
        name,
        axis,
        tuple(s[k] for k in ("craft", "board", "firmware")),
        fit,
        signs,
        bound,
        len(np.unique(g[validation])),
        b,
        g,
    )


def assess(name, data, j, details=False):
    b, g = get_windows(data, j)
    s = data.session
    record = prepare_record(name, s, j, b, g)
    if details:
        return record, {}
    axis = record.axis
    active = record.active()
    test = (g % 5 == 4) & active
    row = record.score(record, test)
    folds = []
    for k in range(5):
        training = g % 5 != k
        cv = learn(b[:, training], g[training], s, axis)
        folds.append(cv.errors(b[:, ~training & active]))
    errors = np.stack(folds)
    row["cv_v4"], row["cv_v6"] = np.sqrt((errors**2).mean(0))
    row["wins"] = int((errors[:, 1] < errors[:, 0]).sum())
    return record, row


def replay(records, rows):
    reserved = [r.blocks[:, r.groups % 5 == 4] for r in records]
    if not all(np.array_equal(b[6:], reserved[0][6:]) for b in reserved):
        raise ValueError("unsynchronized axes")
    for name in ("baseline", "weighted"):
        fits = [
            Fit(j, getattr(r.fit, name), r.signs, np.zeros((len(VARIANTS), len(TERMS))))
            for j, r in enumerate(records)
        ]
        out, _ = simulate(fits, reserved)
        tail = slice(round(0.1 * fits[0].body.model.rate), None)
        for j, (b, row) in enumerate(zip(reserved, rows, strict=True)):
            active = b[0].std(1) >= 5
            delta = out[j, 0, active, tail] - b[1, active, tail]
            row["rmse_" + name] = np.sqrt(np.mean(delta**2))


def study(*, details=False):
    records = []
    cache = ROOT / "build/closed-loop"
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            s = library.import_file(path)["sessions"][0]
            names = [f"{k}[{i}]" for i in range(3) for k in FIELDS] + [
                f"{k}[{i}]" for i in range(4) for k in ("motorPercent", "eRPM")
            ]
            data = Traces(cache / s["arrow"], s, [*names, "motorMargin"])
            local = []
            rows = []
            for j, axis in enumerate(AXES):
                if not all(f"{k}[{j}]" in data.values for k in FIELDS):
                    print(path.name, axis, "channels", file=sys.stderr)
                    continue
                record, row = assess(path.name, data, j, details)
                if details:
                    yield from record.details()
                    continue
                local.append(record)
                rows.append(row)
            if len(local) == 3:
                replay(local, rows)
            records.extend(local)
            yield from rows
    for r in records:
        for target in records:
            if (
                r.name == target.name
                or r.axis != target.axis
                or not all(r.identity)
                or r.identity != target.identity
            ):
                continue
            if abs(
                r.fit.baseline.model.rate / target.fit.baseline.model.rate - 1
            ) > 0.0002 or not np.array_equal(r.signs, target.signs):
                raise ValueError("incompatible target")
            yield r.score(target, target.active())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--windows",
        action="store_true",
        help="export individual windows instead of benchmark scores",
    )
    rows = list(study(details=parser.parse_args().windows))
    w = csv.DictWriter(
        sys.stdout,
        fieldnames=list(dict.fromkeys(k for row in rows for k in row)),
        lineterminator="\n",
    )
    w.writeheader()
    for row in rows:
        w.writerow(
            {
                k: round(float(v), 5) if isinstance(v, float) else v
                for k, v in row.items()
            }
        )
