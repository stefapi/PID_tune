"""Append-only local event reviews, independent of decoder caches."""

import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass

from pid_tune import i18n


@dataclass(frozen=True)
class Identity:
    method: str
    kind: str
    axis: str
    at_us: int
    anchor: int
    direction: int

    @classmethod
    def of(cls, method, event):
        return cls(
            method, event.kind, event.axis, event.at_us, event.anchor, event.direction
        )


@dataclass(frozen=True)
class Review:
    decision: str = ""
    correction: str = ""
    note: str = ""
    revision: int = 0
    date: str = ""
    source: Identity | None = None

    @property
    def blocked(self):
        return self.decision in ("excluded", "wrong")

    @property
    def active(self):
        return bool(self.decision or self.note)


def connect(cache):
    db = sqlite3.connect(cache / "annotations.sqlite", timeout=2)
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS reviews(
        sha TEXT NOT NULL, offset INTEGER NOT NULL, identity TEXT NOT NULL,
        revision INTEGER NOT NULL, decision TEXT NOT NULL, correction TEXT NOT NULL,
        note TEXT NOT NULL, date TEXT DEFAULT CURRENT_TIMESTAMP, source TEXT,
        PRIMARY KEY(sha,offset,identity,revision))""")
        return db
    except sqlite3.Error:
        db.close()
        raise


def history(cache, session) -> dict[Identity, list[Review]]:
    if not session.get("sha256") or not (cache / "annotations.sqlite").exists():
        return {}
    with closing(connect(cache)) as db:
        rows = db.execute(
            """SELECT identity,decision,correction,note,revision,date,source
          FROM reviews WHERE sha=? AND offset=? ORDER BY revision DESC""",
            (session["sha256"], session["offset"]),
        )
        result: dict[Identity, list[Review]] = {}
        for key, decision, correction, note, rev, date, source in rows:
            item = Review(
                decision,
                correction,
                note,
                rev,
                date,
                Identity(**json.loads(source)) if source else None,
            )
            result.setdefault(Identity(**json.loads(key)), []).append(item)
        return result


def save(cache, session, key, expected, item):
    if not session.get("sha256"):
        raise ValueError(i18n.text("Source fingerprint unavailable."))
    if item.decision not in ("", "confirmed", "wrong", "excluded") or (
        item.decision == "wrong"
    ) != bool(item.correction.strip()):
        raise ValueError(
            i18n.text("Specify the correction only for a misclassified maneuver.")
        )
    scope = (
        session["sha256"],
        session["offset"],
        json.dumps(asdict(key), sort_keys=True),
    )
    with closing(connect(cache)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        revision = db.execute(
            "SELECT coalesce(max(revision),0) FROM reviews WHERE sha=? AND offset=? AND identity=?",
            scope,
        ).fetchone()[0]
        if revision != expected:
            raise ValueError(
                i18n.text("Annotation modified elsewhere. Read the last revision.")
            )
        db.execute(
            """INSERT INTO reviews(sha,offset,identity,revision,decision,correction,note,source)
            VALUES(?,?,?,?,?,?,?,?)""",
            (
                *scope,
                revision + 1,
                item.decision,
                item.correction.strip(),
                item.note.strip(),
                json.dumps(asdict(item.source), sort_keys=True)
                if item.source
                else None,
            ),
        )


def unmatched(records, keys):
    linked = {v[0].source for k, v in records.items() if k in keys and v[0].active}
    return {
        k: v[0]
        for k, v in records.items()
        if k not in keys and k not in linked and v[0].active
    }


def _endpoint(stop):
    return json.dumps([*stop.source, asdict(stop.identity)], sort_keys=True)


def pair_exclusions(cache, origin):
    """Only the pair is excluded. Either endpoint may be selected first."""
    if not (cache / "annotations.sqlite").exists():
        return set()
    key = _endpoint(origin)
    with closing(connect(cache)) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='excluded_pairs'"
        ).fetchone():
            return set()
        rows = db.execute("SELECT a,b FROM excluded_pairs WHERE a=? OR b=?", (key, key))
        result = set()
        for a, b in rows:
            sha, offset, identity = json.loads(b if a == key else a)
            result.add(((sha, offset), Identity(**identity)))
        return result


def exclude_pair(cache, origin, candidate, exclude):
    a, b = sorted((_endpoint(origin), _endpoint(candidate)))
    if a == b:
        raise ValueError(i18n.text("Same pair."))
    with closing(connect(cache)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS excluded_pairs(a TEXT,b TEXT,date TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(a,b))"
        )
        if exclude:
            db.execute("INSERT OR IGNORE INTO excluded_pairs(a,b) VALUES(?,?)", (a, b))
        else:
            db.execute("DELETE FROM excluded_pairs WHERE a=? AND b=?", (a, b))


def excluded_endpoints(cache, session):
    """Stable content of pair exclusions involving this flight, in either order."""
    if not (cache / "annotations.sqlite").exists():
        return []
    with closing(connect(cache)) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='excluded_pairs'"
        ).fetchone():
            return []
        prefix = json.dumps([session["sha256"], session["offset"]])[:-1] + ",%"
        return db.execute(
            "SELECT a,b FROM excluded_pairs WHERE a LIKE ? OR b LIKE ? ORDER BY a,b",
            (prefix, prefix),
        ).fetchall()
