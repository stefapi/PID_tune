"""Local hardware history, independent of disposable Arrow files and event notes."""

import json
import math
import re
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from uuid import uuid4

from pid_tune import i18n

from ..analysis.capabilities import erpm_scale, pole_pairs

VERSION = 2


@dataclass(frozen=True)
class Hardware:
    name: str
    size_in: float | None = None
    mass_g: float | None = None
    motors: str = ""
    kv_rpm_per_v: float | None = None
    poles: int | None = None
    props: str = ""
    board: str = ""
    esc: str = ""
    battery: str = ""

    def __post_init__(self):
        if not self.name.strip():
            raise ValueError(i18n.text("Enter a drone name."))
        for n in (self.size_in, self.mass_g, self.kv_rpm_per_v):
            if n is not None and (
                type(n) not in (int, float) or not math.isfinite(n) or n <= 0
            ):
                raise ValueError(
                    i18n.text("Size, mass and KV must be positive or left empty.")
                )
        if self.poles is not None:
            pole_pairs(self.poles)


@dataclass(frozen=True)
class Profile:
    uid: str
    revision: int
    hardware: Hardware
    archived: bool = False
    photo: bytes | None = None


@dataclass(frozen=True)
class Flight:
    key: tuple[str, int]
    log: dict
    uid: str | None
    snapshot: Hardware | None
    correction: int | None
    revision: int

    @property
    def recorded(self):
        value = self.log.get("parameters", {}).get("motor_poles", {}).get("value")
        try:
            pole_pairs(value)
        except ValueError:
            return None
        return value

    @property
    def poles(self):
        if self.correction:
            return self.correction, "correction"
        if self.recorded:
            return self.recorded, i18n.text("log")
        if self.snapshot and self.snapshot.poles:
            return self.snapshot.poles, i18n.text("Profile confirmed")
        return None, i18n.text("unknown", context="profiles")

    def suggests(self, profile):
        h = profile.hardware
        return (
            not profile.archived
            and bool(h.board.strip())
            and all(
                (self.log[k] or "").strip().casefold() == v.strip().casefold()
                for k, v in (("craft", h.name), ("board", h.board))
            )
        )


def context(s):
    segments = [seg for seg in s.get("flight_segments") or () if isinstance(seg, dict)]
    modes = {
        seg["mode"]
        for seg in segments
        if seg.get("armed")
        and seg.get("mode") in ("acro", "angle", "horizon", "assisted")
    }
    if any(seg.get("armed") and seg.get("chirp_requested") for seg in segments):
        modes.add("chirp_requested")
    return {
        "modes": sorted(modes),
        "family": s.get("family"),
        "measured_hz": s.get("measured_hz"),
        "nominal_hz": s.get("nominal_hz"),
    }


def _store(db, key, s):
    if not s.get("frames") or not isinstance(s.get("parameters"), dict):
        return
    if any(not isinstance(value, dict) for value in s["parameters"].values()):
        return
    if any(
        s.get(k) is not None and not isinstance(s[k], str)
        for k in ("file", "craft", "board", "firmware", "start_datetime")
    ):
        return
    log = {
        k: s.get(k)
        for k in (
            "file",
            "index",
            "craft",
            "board",
            "firmware",
            "start_datetime",
            "parameters",
        )
    }
    log.update(context(s))
    db.execute(
        """INSERT INTO flights(sha,offset,log) VALUES(?,?,?)
    ON CONFLICT(sha,offset) DO UPDATE SET log=excluded.log""",
        (*key, json.dumps(log, allow_nan=False)),
    )


def _initialize(db, cache):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == VERSION:
        return
    if version not in (0, 1):
        raise ValueError(
            i18n.text("Incompatible library version ({0}).").format(f"{version}")
        )
    if version == 0:
        db.execute("""CREATE TABLE profiles(uid TEXT PRIMARY KEY,revision INTEGER NOT NULL,
            hardware TEXT NOT NULL,archived INTEGER NOT NULL,photo BLOB)""")
        db.execute("""CREATE TABLE flights(sha TEXT,offset INTEGER,log TEXT NOT NULL,
            uid TEXT REFERENCES profiles(uid),snapshot TEXT,correction INTEGER,
            revision INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(sha,offset))""")
        db.execute("""CREATE TABLE changes(sha TEXT,offset INTEGER,revision INTEGER,
            uid TEXT,snapshot TEXT,correction INTEGER,changed TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(sha,offset,revision))""")
    index = cache / "index.sqlite"
    if index.exists():
        with closing(
            sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)
        ) as old:
            for sha, offset, payload in old.execute(
                "SELECT source_sha256,offset,report FROM sessions ORDER BY rowid"
            ):
                try:
                    s = json.loads(payload)
                    if isinstance(s, dict) and s.get("frames"):
                        key = (sha, offset)
                        if version == 1:
                            prior = db.execute(
                                "SELECT log FROM flights WHERE sha=? AND offset=?", key
                            ).fetchone()
                            if prior:
                                log = json.loads(prior[0])
                                log.update(context(s))
                                db.execute(
                                    "UPDATE flights SET log=? WHERE sha=? AND offset=?",
                                    (json.dumps(log), *key),
                                )
                                continue
                        _store(db, key, s)
                except ValueError, TypeError:
                    continue
    db.execute(f"PRAGMA user_version={VERSION}")


@contextmanager
def database(cache):
    cache.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(cache / "profiles.sqlite")) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        _initialize(db, cache)
        yield db


def register(cache, sessions):
    with database(cache) as db:
        for s in sessions:
            if s.get("sha256") and "offset" in s:
                _store(db, (s["sha256"], s["offset"]), s)


def library(cache):
    with database(cache) as db:
        profiles = [
            Profile(uid, r, Hardware(**json.loads(h)), bool(a), photo)
            for uid, r, h, a, photo in db.execute(
                "SELECT uid,revision,hardware,archived,photo FROM profiles"
            )
        ]
        flights = _flights(db)
    return sorted(
        profiles, key=lambda p: (p.archived, p.hardware.name.casefold(), p.uid)
    ), flights


def _flights(db, uid=None):
    query = "SELECT sha,offset,log,uid,snapshot,correction,revision FROM flights"
    if uid is not None:
        query += " WHERE uid=?"
    return [
        Flight(
            (sha, offset),
            json.loads(log),
            owner,
            Hardware(**json.loads(h)) if h else None,
            c,
            r,
        )
        for sha, offset, log, owner, h, c, r in db.execute(
            query + " ORDER BY rowid DESC", () if uid is None else (uid,)
        )
    ]


def setting_history(cache, key):
    """Only explicit associations count, including after a profile rename."""
    with database(cache) as db:
        row = db.execute(
            "SELECT uid FROM flights WHERE sha=? AND offset=?", key
        ).fetchone()
        return _flights(db, row[0]) if row and row[0] else []


def save(cache, hardware, photo=None, *, previous=None, archived=False):
    uid = previous.uid if previous else uuid4().hex
    revision = previous.revision + 1 if previous else 1
    values = (revision, json.dumps(asdict(hardware)), archived, photo, uid)
    with database(cache) as db:
        if previous:
            if not db.execute(
                "UPDATE profiles SET revision=?,hardware=?,archived=?,photo=? WHERE uid=? AND revision=?",
                (*values, previous.revision),
            ).rowcount:
                raise ValueError(
                    i18n.text("This profile has changed. Reopen the library.")
                )
        else:
            db.execute(
                "INSERT INTO profiles(revision,hardware,archived,photo,uid) VALUES(?,?,?,?,?)",
                values,
            )
    return Profile(uid, revision, hardware, archived, photo)


def _change(db, flight, uid, snapshot, correction):
    values = (
        uid,
        json.dumps(asdict(snapshot)) if snapshot else None,
        correction,
        *flight.key,
        flight.revision,
    )
    if not db.execute(
        """UPDATE flights SET uid=?,snapshot=?,correction=?,revision=revision+1
        WHERE sha=? AND offset=? AND revision=?""",
        values,
    ).rowcount:
        raise ValueError(i18n.text("This session has changed. Reopen the library."))
    db.execute(
        """INSERT INTO changes(sha,offset,revision,uid,snapshot,correction)
        SELECT sha,offset,revision,uid,snapshot,correction FROM flights WHERE sha=? AND offset=?""",
        flight.key,
    )


def associate(cache, flight, profile):
    with database(cache) as db:
        if profile is None:
            _change(db, flight, None, None, flight.correction)
            return
        if not db.execute(
            "SELECT 1 FROM profiles WHERE uid=? AND revision=? AND archived=0",
            (profile.uid, profile.revision),
        ).fetchone():
            raise ValueError(
                i18n.text("Archived or modified profile. Reopen the library.")
            )
        _change(db, flight, profile.uid, profile.hardware, flight.correction)


def correct(cache, flight, poles):
    if poles is not None:
        pole_pairs(poles)
    with database(cache) as db:
        _change(db, flight, flight.uid, flight.snapshot, poles)


def live_flights(cache, sessions):
    """Use the current import with the confirmed snapshot, without reading photos."""
    flights = []
    with database(cache) as db:
        for s in sessions:
            key = s["sha256"], s["offset"]
            row = db.execute(
                "SELECT uid,snapshot,correction,revision FROM flights WHERE sha=? AND offset=?",
                key,
            ).fetchone()
            uid, h, c, r = row or (None, None, None, 0)
            flights.append(
                Flight(
                    key,
                    s | context(s),
                    uid,
                    Hardware(**json.loads(h)) if h else None,
                    c,
                    r,
                )
            )
    return flights


def session_poles(cache, s):
    if not s.get("sha256") or not (cache / "profiles.sqlite").exists():
        return None, i18n.text("unknown", context="profiles")
    return live_flights(cache, [s])[0].poles


def rpm_view(cache, session):
    """Overlay local mechanical conversions without mutating the import or its headers."""
    if session.get("rpm_origin"):
        return session
    poles, origin = session_poles(cache, session)
    if origin not in ("correction", i18n.text("Profile confirmed")):
        return session
    caps = session.get("capabilities", {})
    conversions = dict(caps.get("conversions", {}))
    unavailable = dict(caps.get("unavailable_conversions", {}))
    scale = erpm_scale(session.get("family"), session.get("parameters", {}))
    for name, field in session.get("fields", {}).items():
        if not (match := re.fullmatch(r"eRPM(\[\d+\])", name)):
            continue
        key = "motorHz" + match[1]
        conversions.pop(key, None)
        if scale and field.get("unit") == "raw_eRPM":
            conversions[key] = {
                "source": name,
                "origin": 0,
                "factor": scale / (60 * pole_pairs(poles)),
                "unit": "Hz",
            }
            unavailable.pop(key, None)
    return session | {
        "rpm_origin": origin,
        "rpm_poles": poles,
        "capabilities": caps
        | {"conversions": conversions, "unavailable_conversions": unavailable},
    }
