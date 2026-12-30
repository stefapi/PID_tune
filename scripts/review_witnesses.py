"""Blind paired review of control inputs. Keep the rank key out of the reader files."""

import argparse
import hashlib
import json
import os
import random
from contextlib import closing
from pathlib import Path

from pid_tune.analysis.witness_ranking import rank
from pid_tune.analysis.witnesses import load, source
from pid_tune.importer import Library
from pid_tune.storage.annotations import pair_exclusions

CHOICES = ("comparable", "different", "uncertain")
ROOT = Path(__file__).resolve().parents[1]
# Only compare logs recorded on the same airframe.
FLIGHT_GROUPS = (
    {"20250907_aosmini_00.bbl", "20250918_aosmini_00.bbl", "20250918_aosmini_01.bbl"},
    {"20250907_flipmini_00.bbl", "20250908_flipmini_00.bbl"},
)


def pools(cache):
    with closing(Library(cache)) as library:
        for path in sorted((ROOT / "data/blackbox/chirp").glob("*.bbl")):
            record = library.import_file(path)
            s = dict(record["sessions"][0], file=path.name, sha256=record["sha256"])
            yield load(cache, s)


def sample(cache, count=10):
    flights = list(pools(cache))
    rng = random.Random(704)
    candidates = []
    for flight in flights:
        group = [
            f
            for f in flights
            if f is flight
            or any(
                {f.session["file"], flight.session["file"]} <= names
                for names in FLIGHT_GROUPS
            )
        ]
        for a in flight.stops:
            visible = rank(
                a,
                group,
                confirmed={source(f.session) for f in group},
                excluded=pair_exclusions(cache, a),
            ).visible
            if len(visible) == 5:
                candidates.append(
                    (
                        a,
                        visible[0].comparison.candidate,
                        visible[4].comparison.candidate,
                    )
                )
    rng.shuffle(candidates)
    used = set()
    result = []

    def key(s):
        return s.source, s.identity

    for a, b, c in candidates:
        pairs = {frozenset((key(a), key(x))) for x in (b, c)}
        if pairs & used:
            continue
        used.update(pairs)
        result.extend([(1, a, b), (5, a, c)])
        if len(result) == 2 * count:
            rng.shuffle(result)
            return result
    raise ValueError("Insufficient distinct pairs")


def sheet(pairs):
    def inputs(s):
        return (s.source, vars(s.identity), s.inputs.series)

    digest = hashlib.sha256(
        json.dumps([(inputs(a), inputs(b)) for _, a, b in pairs]).encode()
    ).hexdigest()
    return {"sample": digest, "reviewer": "", "ratings": [""] * len(pairs)}


def score(pairs, data):
    expected = sheet(pairs)
    if not isinstance(data, dict):
        raise TypeError("Invalid review form")
    ratings = data.get("ratings")
    if (
        data.get("sample") != expected["sample"]
        or not isinstance(data.get("reviewer"), str)
        or not data["reviewer"].strip()
        or not isinstance(ratings, list)
        or len(ratings) != len(pairs)
        or any(x not in CHOICES for x in ratings)
    ):
        raise ValueError("Reading incomplete or sample incompatible")
    groups = {1: [], 5: []}
    sources = {}
    for (position, a, _), rating in zip(pairs, ratings, strict=True):
        groups[position].append(rating)
        sources.setdefault((a.source, a.identity), {})[position] = rating
    return {
        "reviewer": data["reviewer"],
        "ranks": {k: {c: g.count(c) for c in CHOICES} for k, g in groups.items()},
        "only_first": sum(
            d[1] == "comparable" and d[5] == "different" for d in sources.values()
        ),
        "only_fifth": sum(
            d[5] == "comparable" and d[1] == "different" for d in sources.values()
        ),
    }


def render(pairs, path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen

    app = QGuiApplication.instance() or QGuiApplication([])
    image = QImage(1440, 60 + len(pairs) * 84, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setFont(QFont("Sans", 11))
    p.drawText(
        12,
        20,
        "150 ms before neutral    •    A blue    B orange    •    axes in °/s and throttle in %    •    same scale within each column",
    )
    for j, title in enumerate(
        (
            "Oriented axis · −100 to 1100",
            "Other axis 1 · ±400",
            "Other axis 2 · ±400",
            "Throttle · 0 to 100",
        )
    ):
        p.drawText(55 + 345 * j, 48, title)
    for i, (_, a, b) in enumerate(pairs):
        top = 60 + i * 84
        p.setPen(QColor("black"))
        p.drawText(8, top + 42, str(i + 1))
        for j, (lo, hi) in enumerate(
            ((-100, 1100), (-400, 400), (-400, 400), (0, 100))
        ):
            x = 52 + j * 345
            p.fillRect(x, top, 328, 78, QColor("#f1f4f7"))
            p.setPen(QColor("#ccd4de"))
            for k in range(1, 4):
                p.drawLine(x, top + 19 * k, x + 327, top + 19 * k)
            for s, color in ((a, "#076ebd"), (b, "#e36800")):
                p.setPen(QPen(QColor(color), 1.8))
                y = s.inputs.series[j]
                if min(y) < lo or max(y) > hi:
                    p.end()
                    raise ValueError(f"Scale too small for channel {j}")
                previous = (0, 0)
                for k, v in enumerate(y):
                    point = (
                        x + round(327 * k / (len(y) - 1)),
                        top + round(77 * (hi - v) / (hi - lo)),
                    )
                    if k:
                        p.drawLine(*previous, *point)
                    previous = point
    p.end()
    if not image.save(str(path)):
        raise OSError(path)
    app.processEvents()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare", type=Path)
    action.add_argument("--score", type=Path)
    args = parser.parse_args()
    pairs = sample(ROOT / "build/response-audit")
    if args.prepare:
        args.prepare.mkdir(parents=True, exist_ok=False)
        render(pairs, args.prepare / "inputs.png")
        (args.prepare / "review.json").write_text(
            json.dumps(sheet(pairs), indent=2) + "\n", encoding="utf8"
        )
    else:
        print(
            json.dumps(
                score(pairs, json.loads(args.score.read_text(encoding="utf8"))),
                indent=2,
            )
        )
