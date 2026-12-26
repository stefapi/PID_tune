"""Blind paired review of control inputs. Keep the rank key out of the reader files."""

import argparse
import hashlib
import json
import os
import random
from pathlib import Path

from diagnose_witnesses import REFERENCE, ROOT, pools

from pid_tune.analysis.witness_ranking import rank
from pid_tune.analysis.witnesses import source
from pid_tune.storage.annotations import pair_exclusions

CHOICES = ("comparable", "different", "uncertain")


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
                {f.session["file"], flight.session["file"]} == set(pair)
                for pair in REFERENCE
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
    raise ValueError("Nombre de paires distinctes insuffisant")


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
        raise TypeError("Fiche de lecture invalide")
    ratings = data.get("ratings")
    if (
        data.get("sample") != expected["sample"]
        or not isinstance(data.get("reviewer"), str)
        or not data["reviewer"].strip()
        or not isinstance(ratings, list)
        or len(ratings) != len(pairs)
        or any(x not in CHOICES for x in ratings)
    ):
        raise ValueError("Lecture incomplète ou échantillon incompatible")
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
        "150 ms avant le neutre    •    A bleu    B orange    •    axes en °/s et gaz en %    •    échelles identiques par colonne",
    )
    for j, title in enumerate(
        (
            "Axe orienté · −100 à 1100",
            "Autre axe 1 · ±400",
            "Autre axe 2 · ±400",
            "Gaz · 0 à 100",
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
                    raise ValueError(f"Échelle insuffisante pour la voie {j}")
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
