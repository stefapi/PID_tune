"""Content-addressed session storage with atomic publication."""

import hashlib
import json
import sqlite3
from pathlib import Path

CACHE_VERSION = 8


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
        self.db.execute("""CREATE TABLE IF NOT EXISTS sessions (
            cache_key TEXT PRIMARY KEY, source_sha256 TEXT NOT NULL, offset INTEGER NOT NULL,
            report TEXT NOT NULL)""")

    def close(self):
        self.db.close()

    def target(self, sha: str, offset: int, versions: dict) -> Path:
        key = hashlib.sha256(
            json.dumps([sha, offset, versions], sort_keys=True).encode()
        ).hexdigest()
        return self.path / (key + ".arrow")

    def get(self, target: Path) -> dict | None:
        row = self.db.execute(
            "SELECT report FROM sessions WHERE cache_key=?", (target.stem,)
        ).fetchone()
        if row and target.is_file():
            return dict(json.loads(row[0]), cached=True)
        return None

    def publish(
        self, temp: Path, target: Path, sha: str, offset: int, report: dict
    ) -> None:
        temp.replace(target)
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO sessions VALUES (?,?,?,?)",
                (target.stem, sha, offset, json.dumps(report)),
            )
