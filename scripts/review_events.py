"""Prepare blind event review sheets, compare reviewers, then score against arbitration."""

import argparse
import json
from contextlib import closing
from pathlib import Path

from pid_tune.analysis import events, review
from pid_tune.analysis.explorer import Traces
from pid_tune.importer import Library


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--session", type=int, default=1)
    parser.add_argument("--cache", type=Path, default=Path("build/response-audit"))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", type=Path)
    mode.add_argument("--agreement", type=Path, nargs=2, metavar=("A", "B"))
    mode.add_argument("--score", type=Path, metavar="ARBITRATION")
    parser.add_argument("--tolerance-us", type=int)
    args = parser.parse_args()
    with closing(Library(args.cache)) as library:
        record = library.import_file(args.source)
    session = next(
        (
            s
            for s in record["sessions"]
            if s["index"] == args.session and s.get("arrow")
        ),
        None,
    )
    if not session or not session["capabilities"]["clock_valid"]:
        parser.error("Session introuvable ou horloge invalide.")
    time = Traces(args.cache / session["arrow"], session, []).time
    blank = review.template(record["sha256"], session, time)
    if args.prepare:
        with args.prepare.open("x", encoding="utf-8") as stream:
            json.dump(blank, stream, indent=2)
        return
    if args.tolerance_us is None:
        parser.error("--tolerance-us requis")
    docs = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in (args.agreement or [args.score])
    ]
    marks = [review.read(doc, blank, time) for doc in docs]
    if args.agreement:
        if (
            docs[0]["reviewer"].strip().casefold()
            == docs[1]["reviewer"].strip().casefold()
        ):
            parser.error("Deux lecteurs distincts sont requis.")
    else:
        timeline = events.analyze_session(args.cache, session)
        if timeline.missing:
            parser.error("Consigne ou gaz manquants.")
        marks.append(review.predictions(timeline, blank["sections"]))
    report = review.compare(marks[0], marks[1], args.tolerance_us, bool(args.score))
    report.update(
        sha256=record["sha256"],
        offset=session["offset"],
        sections=len(blank["sections"]),
        reviewers=[d["reviewer"] for d in docs],
        detector=events.PROFILE if args.score else None,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, OSError) as exc:
        raise SystemExit(str(exc)) from exc
