"""Report coverage, outcome and reserve test on identical held-out gestures."""

import csv
from pathlib import Path


def read(name):
    with (Path(__file__).resolve().parents[1] / "data/reference" / name).open(
        newline=""
    ) as stream:
        return list(csv.DictReader(stream))


def audit():
    rows = read("reserve.csv")
    motors = read("authority.csv")
    for mode in ("local", "transfer"):
        for key in ("v18", "mixer", "v19"):
            selected = [r for r in rows if r["mode"] == mode and int(r[key])]
            unique = {(r["target"], r["axis"], r[key]) for r in selected}
            tests = [
                r
                for r in motors
                if r["mode"] == mode
                and (r["target"], r["axis"], r["candidate"]) in unique
            ]
            assert len(unique) == len(tests)
            print(
                mode,
                key,
                "chosen, pass, reserve",
                len(selected),
                sum(int(r[key + "_pass"]) for r in selected),
                sum(int(r[key + "_reserved"]) for r in selected),
                "distinct, shift, loss, reserve OK, missing",
                len(tests),
                sum(float(r["shift_pct"]) > 0 for r in tests),
                sum(float(r["loss_pct"]) > 0 for r in tests),
                sum(bool(r["risk"]) and float(r["risk"]) <= 0.1 for r in tests),
                sum(not r["risk"] for r in tests),
            )
    stress = read("stress.csv")
    for factor in (1, 1.5, 2):
        subset = [r for r in stress if float(r["stress"]) == factor]
        print(
            "stress",
            factor,
            len(subset),
            "loss cases",
            sum(float(r["loss_pct"]) > 0 for r in subset),
            "max shift, loss, ms, impact",
            *[
                max(float(r[k]) for r in subset)
                for k in ("shift_peak", "loss_peak", "loss_ms", "impact_rms")
            ],
        )


if __name__ == "__main__":
    audit()
