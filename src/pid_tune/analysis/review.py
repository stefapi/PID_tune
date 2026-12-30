"""One-to-one event matching on fully reviewed, contiguous source intervals."""

from collections import defaultdict
from dataclasses import dataclass
from math import sqrt
from statistics import median

from pid_tune import i18n


@dataclass(frozen=True, order=True)
class Mark:
    segment: int
    kind: str
    axis: str
    regime: str
    direction: int
    at_us: int
    frame: int


def template(sha, session, time):
    sections = []
    for a, b in session["free_flight_ranges"]:
        sections.append(
            {
                "first": a,
                "stop": b,
                "start_us": int(time[a]),
                "end_us": int(time[b - 1]),
                "reviewed": False,
                "events": [],
            }
        )
    if not sections:
        raise ValueError(i18n.text("No free Acro range."))
    return {
        "schema": "flight-review-v1",
        "sha256": sha,
        "offset": session["offset"],
        "reviewer": "",
        "sections": sections,
    }


def read(document, expected, time):
    if not isinstance(document["reviewer"], str) or not document["reviewer"].strip():
        raise ValueError(i18n.text("Missing editor ID."))
    if any(document[k] != expected[k] for k in ("schema", "sha256", "offset")):
        raise ValueError(i18n.text("Different source or session."))
    marks = []
    used = set()
    for i, (section, reference) in enumerate(
        zip(document["sections"], expected["sections"], strict=True)
    ):
        if (
            any(
                section[k] != reference[k]
                for k in ("first", "stop", "start_us", "end_us")
            )
            or section["reviewed"] is not True
            or not isinstance(section["events"], list)
        ):
            raise ValueError(
                i18n.text("Range {0} incomplete or modified.").format(f"{i + 1}")
            )
        for item in section["events"]:
            frame = item["frame"]
            kind = item["kind"]
            axis = item["axis"]
            regime = item["regime"]
            sign = item["direction"]
            if (
                type(frame) is not int
                or not reference["first"] <= frame < reference["stop"]
                or kind not in ("stop", "reverse", "throttle")
                or axis
                not in (("gas",) if kind == "throttle" else ("roll", "pitch", "yaw"))
                or type(sign) is not int
                or sign not in (-1, 1)
                or regime not in ("low", "held", "variable", "unknown")
                or (frame, axis) in used
            ):
                raise ValueError(
                    i18n.text(
                        "Invalid or duplicated annotation on the range {0}."
                    ).format(f"{i + 1}")
                )
            used.add((frame, axis))
            marks.append(Mark(i, kind, axis, regime, sign, int(time[frame]), frame))
    return marks


def predictions(timeline, sections):
    result = []
    i = 0
    for e in timeline.events:
        while e.anchor >= sections[i]["stop"]:
            i += 1
        if e.anchor < sections[i]["first"]:
            raise ValueError(i18n.text("Event outside range"))
        result.append(
            Mark(
                i,
                e.kind,
                e.axis,
                e.gas.state if e.gas else "unknown",
                e.direction,
                e.at_us,
                e.anchor,
            )
        )
    return result


def match(left, right, tolerance):
    """Chronological pairing maximizes cardinality for a fixed symmetric tolerance."""
    if tolerance < 0:
        raise ValueError(i18n.text("Negative tolerance."))
    a = iter(sorted(left))
    b = iter(sorted(right))
    x, y = next(a, None), next(b, None)
    while x is not None or y is not None:
        if x and y and abs(x.at_us - y.at_us) <= tolerance:
            yield x, y
            x, y = next(a, None), next(b, None)
        elif y is None or (x and x < y):
            yield x, None
            x = next(a, None)
        else:
            yield None, y
            y = next(b, None)


def ratio(k, n):
    if not n:
        return None
    z = 1.95996398454
    p = k / n
    mid = (k + z * z / 2) / (n + z * z)
    half = z * sqrt(k * (1 - p) + z * z / 4) / (n + z * z)
    return {"value": p, "wilson95": [max(0, mid - half), min(1, mid + half)]}


def compare(reference, other, tolerance, scoring=False):
    if type(tolerance) is not int or tolerance < 0:
        raise ValueError(i18n.text("Tolerance must be a nonnegative integer."))
    groups = defaultdict(lambda: [[], []])
    for side, marks in enumerate((reference, other)):
        for m in marks:
            groups[m.kind, m.axis, m.regime, m.segment, m.direction][side].append(m)
    totals = defaultdict(lambda: [0, 0, 0])
    deviations = []
    differences = []
    for key, (left, right) in sorted(groups.items()):
        counts = totals[key[:3]]
        for a, b in match(left, right, tolerance):
            if a and b:
                counts[0] += 1
                deviations.append(abs(a.at_us - b.at_us))
            else:
                counts[1 if a else 2] += 1
                differences.append(
                    {
                        "frame": (a or b).frame,
                        "axis": key[1],
                        "kind": key[0],
                        "regime": key[2],
                        "direction": key[4],
                        "status": (
                            ("missed" if a else "false_positive")
                            if scoring
                            else ("only_a" if a else "only_b")
                        ),
                    }
                )

    def stats(hits, missed, extra):
        if scoring:
            return {
                "matched": hits,
                "missed": missed,
                "false_positive": extra,
                "precision": ratio(hits, hits + extra),
                "recall": ratio(hits, hits + missed),
            }
        return {"matched": hits, "only_a": missed, "only_b": extra}

    return {
        "tolerance_us": tolerance,
        "median_abs_us": median(deviations) if deviations else None,
        "total": stats(*(sum(v[i] for v in totals.values()) for i in range(3))),
        "groups": [
            {"kind": k, "axis": axis, "regime": regime, **stats(*values)}
            for (k, axis, regime), values in totals.items()
        ],
        "differences": differences,
    }
