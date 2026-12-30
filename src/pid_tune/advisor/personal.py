"""Local evidence notebook. No registration of tuning rules or automatic targets."""

import json
from dataclasses import asdict, dataclass
from hashlib import sha256

from pid_tune import i18n

from ..blackbox.settings import AXES
from ..storage.annotations import excluded_endpoints, history
from ..storage.profiles import Flight, database, live_flights, setting_history
from .filters import STAGES
from .gains import KEYS, configuration
from .multivol import paired_measures, recorded_step

ROLES = ("repeat", "calibration", "validation")


def parameter_key(setting, axis):
    if setting in ("P", "D", "D Max") and axis in AXES:
        return KEYS[setting].format(axis=axis)
    if setting in STAGES:
        return setting + "_static_hz"
    return None


def fingerprint(cache, flight):
    session = {"sha256": flight.key[0], "offset": flight.key[1]}
    exclusions = sorted(
        (asdict(k) for k, v in history(cache, session).items() if v[0].blocked), key=str
    )
    data = [
        flight.key,
        flight.uid,
        flight.revision,
        configuration(flight.log),
        flight.log.get("nominal_hz"),
        exclusions,
        excluded_endpoints(cache, session),
    ]
    return sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Book:
    scope: str
    key: str
    axes: tuple
    reference: Flight
    entries: tuple
    stale: int
    reserved: frozenset
    minimum: int | None

    @property
    def used(self):
        return {self.reference.key[0]} | self.reserved

    def values(self, role):
        return {e["value"] for e in self.entries if e["role"] == role}

    def check(self, a, b, role, minimum):
        if (
            role not in ROLES
            or type(minimum) is not int
            or minimum < 1
            or (self.minimum and minimum != self.minimum)
        ):
            raise ValueError(i18n.text("The measurement protocol has changed."))
        if (
            not a.key[0]
            or not b.key[0]
            or a.key[0] == b.key[0]
            or self.used.intersection((a.key[0], b.key[0]))
        ):
            raise ValueError(
                i18n.text(
                    "Choose two separate files. Exclude the reference and previously recorded trials."
                )
            )
        if recorded_step(
            self.reference, a, self.key
        ).status != "repeat" or configuration(a.log) != configuration(
            self.reference.log
        ):
            raise ValueError(
                i18n.text("Flight A must use the reference configuration.")
            )
        step = recorded_step(a, b, self.key)
        if role == "repeat":
            if step.status != "repeat" or configuration(b.log) != configuration(a.log):
                raise ValueError(
                    i18n.text("Repeat A/A requires two identical configurations.")
                )
        else:
            if not self.values("repeat"):
                raise ValueError(i18n.text("First measure a repeat A/A."))
            if step.status != "isolated":
                raise ValueError(
                    i18n.text(
                        "B shall differ only by the chosen setting and remain in the field studied."
                    )
                )
            if role == "validation" and step.value not in self.values("calibration"):
                raise ValueError(
                    i18n.text(
                        "The validation shall reproduce a value already measured in calibration."
                    )
                )
        return step.value


def read_book(cache, session, setting, axis):
    key = parameter_key(setting, axis)
    if not key:
        raise ValueError(i18n.text("Adjustment not supported."))
    (ref,) = live_flights(cache, [session])
    if not ref.uid or not ref.snapshot:
        raise ValueError(i18n.text("Match active flight to a profile in My drones."))
    scope = json.dumps([1, ref.uid, ref.key, ref.revision, configuration(ref.log), key])
    with database(cache) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS personal_trials(
        scope TEXT, pair TEXT, evidence TEXT NOT NULL, PRIMARY KEY(scope,pair))""")
        saved = [
            json.loads(r[0])
            for r in db.execute(
                "SELECT evidence FROM personal_trials WHERE scope=? ORDER BY rowid",
                (scope,),
            )
        ]
    known = {f.key: f for f in setting_history(cache, ref.key)}
    entries = []
    for e in saved:
        if all(
            (f := known.get((r["sha"], r["offset"])))
            and fingerprint(cache, f) == r["revision"]
            for r in e["files"]
        ):
            entries.append(e)
    return Book(
        scope,
        key,
        AXES if setting in STAGES else (axis,),
        ref,
        tuple(entries),
        len(saved) - len(entries),
        frozenset(r["sha"] for e in saved for r in e["files"]),
        saved[0]["minimum"] if saved else None,
    )


def measure(cache, book, sessions, role, minimum, cancelled=lambda: False):
    a, b = live_flights(cache, sessions)
    value = book.check(a, b, role, minimum)
    files = [
        {
            "sha": f.key[0],
            "offset": f.key[1],
            "name": f.log["file"],
            "index": f.log["index"],
            "revision": fingerprint(cache, f),
        }
        for f in (a, b)
    ]
    results = {}
    for axis in book.axes:
        if cancelled():
            raise InterruptedError
        try:
            count, deltas = paired_measures(cache, sessions, axis, minimum, cancelled)
        except ValueError as exc:
            raise ValueError(
                f"{dict(zip(AXES, (i18n.text('Roll'), i18n.text('Pitch'), i18n.text('Yaw')), strict=True))[axis]} · {exc}"
            ) from exc
        results[axis] = {"count": count, "deltas": deltas}
    return {
        "role": role,
        "minimum": minimum,
        "value": value,
        "files": files,
        "results": results,
    }


def save(cache, book, entry):
    """Commit a complete pair once, guarding against edits during analysis."""
    refs = entry["files"]
    known = {f.key: f for f in setting_history(cache, book.reference.key)}
    flights = [known.get((r["sha"], r["offset"])) for r in refs]
    ref = known.get(book.reference.key)
    if (
        not ref
        or ref.revision != book.reference.revision
        or configuration(ref.log) != configuration(book.reference.log)
    ):
        raise ValueError(i18n.text("Modified reference. Reopen the assistant."))
    if any(
        not f or fingerprint(cache, f) != r["revision"]
        for f, r in zip(flights, refs, strict=True)
    ):
        raise ValueError(
            i18n.text("Profile or exclusions modified. Recalculate the pair.")
        )
    if book.check(*flights, entry["role"], entry["minimum"]) != entry["value"] or set(
        entry["results"]
    ) != set(book.axes):
        raise ValueError(i18n.text("Incompatible measures."))
    pair = json.dumps(sorted(r["sha"] for r in refs))
    with database(cache) as db:
        if (
            db.execute(
                "SELECT count(*) FROM personal_trials WHERE scope=?", (book.scope,)
            ).fetchone()[0]
            != len(book.entries) + book.stale
        ):
            raise ValueError(i18n.text("The record has changed. Reopen the wizard."))
        db.execute(
            "INSERT INTO personal_trials VALUES(?,?,?)",
            (book.scope, pair, json.dumps(entry, allow_nan=False)),
        )


def candidate(book, flight, role, value):
    """Classify an imported session without looking at the measured outcomes."""
    if flight.key[0] == book.reference.key[0]:
        return "reference"
    if flight.key[0] in book.reserved:
        return "used"
    if flight.uid != book.reference.uid:
        return "profile"
    step = recorded_step(book.reference, flight, book.key)
    if step.status == "repeat":
        return (
            "A"
            if configuration(flight.log) == configuration(book.reference.log)
            else "incomplete"
        )
    if step.status != "isolated":
        return step.status
    if role == "repeat":
        return "changed"
    if value is not None and step.value != value:
        return "other"
    return "B"
