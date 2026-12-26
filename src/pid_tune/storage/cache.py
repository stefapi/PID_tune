"""Content-addressed session storage with atomic publication."""

import hashlib
import json
import sqlite3
from pathlib import Path

CACHE_VERSION = 9
INDEX_VERSION = 1


def _initialize(db: sqlite3.Connection) -> None:
    if db.execute("PRAGMA user_version").fetchone()[0] == INDEX_VERSION:
        return
    # Serialize the first open by concurrent importers, including legacy databases.
    with db:
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, INDEX_VERSION):
            raise ValueError(f"unsupported cache index version {version}")
        if version == 0:
            db.execute("""CREATE TABLE IF NOT EXISTS sessions (
                cache_key TEXT PRIMARY KEY, source_sha256 TEXT NOT NULL, offset INTEGER NOT NULL,
                report TEXT NOT NULL)""")
            # Leave the original four columns intact for older clients.
            db.execute("""CREATE TABLE session_checks (
                cache_key TEXT PRIMARY KEY, stamp TEXT NOT NULL)""")
            db.execute(f"PRAGMA user_version = {INDEX_VERSION}")


def _stamp(target: Path, payload: str) -> str:
    # Detect edits and replacements without re-reading hundreds of MB per hit.
    stat = target.stat()
    identity = (
        target.name,
        stat.st_size,
        stat.st_ino,
        stat.st_mtime_ns,
        stat.st_ctime_ns,
    )
    return hashlib.sha256((repr(identity) + payload).encode()).hexdigest()


def snapshot(path: Path, target: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source, target.open("xb") as out:
        while chunk := source.read(1024**2):
            out.write(chunk)
            digest.update(chunk)
    return digest.hexdigest()


def extract(source: Path, offset: int, end: int, dest: Path) -> None:
    with source.open("rb") as f, dest.open("wb") as out:
        f.seek(offset)
        remaining = end - offset
        while remaining:
            chunk = f.read(min(remaining, 1024**2))
            if not chunk:
                raise ValueError("truncated source")
            out.write(chunk)
            remaining -= len(chunk)


class SessionCache:
    def __init__(self, path: Path):
        self.path = path.resolve()
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path / "index.sqlite")
        try:
            _initialize(self.db)
        except BaseException:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def target(self, sha: str, offset: int, versions: dict) -> Path:
        key = hashlib.sha256(
            json.dumps([sha, offset, versions], sort_keys=True).encode()
        ).hexdigest()
        return self.path / (key + ".arrow")

    def get(self, target: Path) -> dict | None:
        row = self.db.execute(
            """SELECT report, stamp FROM sessions JOIN session_checks USING(cache_key)
               WHERE cache_key=?""",
            (target.stem,),
        ).fetchone()
        if row is None:
            return None
        payload, stamp = row
        try:
            if not isinstance(payload, str) or _stamp(target, payload) != stamp:
                return None
        except FileNotFoundError:
            return None
        return dict(json.loads(payload), cached=True)

    def publish(
        self, temp: Path, target: Path, sha: str, offset: int, report: dict
    ) -> None:
        payload = json.dumps(report, allow_nan=False)
        with self.db:
            # Never stamp a concurrent writer's replacement with our report.
            self.db.execute("BEGIN IMMEDIATE")
            temp.replace(target)
            self.db.execute(
                "INSERT OR REPLACE INTO sessions VALUES (?,?,?,?)",
                (target.stem, sha, offset, payload),
            )
            self.db.execute(
                "INSERT OR REPLACE INTO session_checks VALUES (?,?)",
                (target.stem, _stamp(target, payload)),
            )
