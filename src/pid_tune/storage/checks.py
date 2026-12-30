"""Append-only before/after records, separate from disposable flight caches."""

import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from uuid import uuid4

from pid_tune import i18n


@dataclass(frozen=True)
class Record:
    uid: str
    revision: int
    created: str
    archived: bool
    data: dict


@contextmanager
def database(cache):
    with closing(sqlite3.connect(cache / "checks.sqlite", timeout=2)) as db, db:
        if db.execute("PRAGMA user_version").fetchone()[0] not in (0, 1):
            raise ValueError(i18n.text("Incompatible record version."))
        db.execute("""CREATE TABLE IF NOT EXISTS checks(
            uid TEXT, revision INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP,
            archived INTEGER, payload TEXT NOT NULL, PRIMARY KEY(uid,revision))""")
        db.execute("PRAGMA user_version=1")
        yield db


def records(cache):
    with database(cache) as db:
        return [
            Record(uid, rev, date, bool(archived), json.loads(payload))
            for uid, rev, date, archived, payload in db.execute(
                "SELECT uid,revision,created,archived,payload FROM checks ORDER BY rowid DESC"
            )
        ]


def save(cache, data, previous=None, *, archived=False):
    uid = previous.uid if previous else uuid4().hex
    expected = previous.revision if previous else 0
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True)
    with database(cache) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT revision,archived,payload FROM checks WHERE uid=? ORDER BY revision DESC LIMIT 1",
            (uid,),
        ).fetchone()
        if (row[0] if row else 0) != expected:
            raise ValueError(
                i18n.text("File modified elsewhere. Reopen the last revision.")
            )
        if row:
            old = json.loads(row[2])
            if row[1] or archived:
                if payload != row[2] or bool(row[1]) == archived:
                    raise ValueError(i18n.text("Invalid archive transition."))
            elif any(
                old["criteria"][k] != data["criteria"][k]
                for k in (
                    "rule",
                    "axis",
                    "parameter",
                    "direction",
                    "note",
                    "objective",
                    "target",
                    "guard",
                )
            ) or old["a"]["key"] != list(data["a"]["key"]):
                raise ValueError(i18n.text("Reference and criteria are fixed."))
            elif "b" in data and old["a"] != json.loads(payload)["a"]:
                raise ValueError(
                    i18n.text("Re-evaluate A separately before selecting B.")
                )
        elif archived or "b" in data:
            raise ValueError(i18n.text("Freeze A before selecting B."))
        db.execute(
            "INSERT INTO checks(uid,revision,archived,payload) VALUES(?,?,?,?)",
            (uid, expected + 1, archived, payload),
        )
    return uid
