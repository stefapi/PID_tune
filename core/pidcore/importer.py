"""Session-level atomic cache. A cancelled import can reuse completed sessions."""

import contextlib
import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path

import pyarrow as pa

from . import __version__
from .decoders import (
    LEGACY_SHA256,
    compare_reference,
    identity,
    legacy_copy,
    load_orange,
    write_orange,
)
from .headers import Session, parameters, sessions
from .timeline import file_timeline

CACHE_VERSION = 6


def snapshot(path: Path, target: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source, target.open("xb") as out:
        while chunk := source.read(1024**2):
            out.write(chunk)
            digest.update(chunk)
    return digest.hexdigest()


def extract(source: Path, session: Session, dest: Path) -> None:
    with source.open("rb") as f, dest.open("wb") as out:
        f.seek(session.offset)
        remaining = session.end - session.offset
        while remaining:
            chunk = f.read(min(remaining, 1024**2))
            if not chunk:
                raise ValueError("truncated source")
            out.write(chunk)
            remaining -= len(chunk)


def decode_session(
    path: Path,
    session: Session,
    exe: Path | None,
    output: Path,
    *,
    audit=False,
    legacy=False,
) -> dict:
    if "time" not in session.names or len(set(session.names)) != len(session.names):
        raise ValueError("missing time or duplicate field")
    comparison = None
    adaptations: dict = {}
    with contextlib.ExitStack() as stack:
        raw = path.with_suffix(".raw.arrow") if exe else None
        if raw:
            stack.callback(raw.unlink, missing_ok=True)
        try:
            events, damage, complete = write_orange(path, session, output, raw)
        except (
            ArithmeticError,
            LookupError,
            TypeError,
            RuntimeError,
            ValueError,
            StopIteration,
        ) as exc:
            raise ValueError(f"Orangebox: {exc}") from exc
        if exe and raw and damage:
            comparison = {"status": "skipped_corrupt_input"}
        elif exe and raw:
            source_path = (
                legacy_copy(path, session, events, adaptations) if legacy else path
            )
            if legacy:
                stack.callback(source_path.unlink, missing_ok=True)
            with pa.memory_map(str(raw), "r") as source:
                candidate = pa.ipc.open_file(source).read_all()
                comparison = compare_reference(
                    source_path, session, exe, candidate, audit
                )
    cuts = {item["frame"] for item in damage if item["recovered"]}
    result = file_timeline(output, session, cuts)
    result["damage"] = [
        {
            "offset": session.data_start + item["start"],
            "bytes": item["end"] - item["start"],
            "after_frames": item["frame"],
            "reason": item["reason"],
            "resume_offset": session.data_start + item["end"]
            if item["recovered"]
            else None,
        }
        for item in damage
    ]
    if damage:
        result["warnings"].append("damaged_stream")
    if not complete:
        result["warnings"].append("missing_end_marker")
    result["decoder"] = "orangebox"
    result["events"] = [
        {"type": int(kind), "offset": session.data_start + start, "bytes": end - start}
        for kind, start, end in events
    ]
    if comparison is not None:
        result["reference_adaptations"] = adaptations
        result["orangebox_audit" if audit else "orangebox_sample"] = comparison
        if comparison["status"] == "skipped_corrupt_input":
            result["warnings"].append("comparison_skipped")
        elif comparison["status"] not in {"sample_agrees", "full_agreement"}:
            result["warnings"].append("decoder_disagreement")
    result["capabilities"] = {
        "inspect": True,
        "clock_valid": not {"invalid_clock", "unexpected_sample_rate"}.intersection(
            result["warnings"]
        ),
        "chirp_detection": result["chirp"] is not None,
        "setpoint_xyz": all(f"setpoint[{i}]" in result["fields"] for i in range(3)),
        # Decoder qualification alone does not validate tuning recommendations.
        "tuning": False,
    }
    result["status"] = "partial" if result["warnings"] else "decoded"
    return result


class Library:
    def __init__(
        self, cache: Path, exe: Path | None = None, *, audit: bool | None = None
    ):
        self.cache = cache.resolve()
        self.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        if audit is not None and exe is None:
            raise ValueError("comparison requires a reference decoder")
        self.exe = exe.resolve() if exe else None
        decoder = identity(self.exe) if self.exe else None
        self.versions = {
            "core": __version__,
            "primary": "orangebox",
            "audit": (True if audit is None else audit) if decoder else None,
            "cache": CACHE_VERSION,
            "reference": decoder,
            "orangebox": load_orange().__version__,
        }
        self.db = sqlite3.connect(self.cache / "index.sqlite")
        self.db.execute("""CREATE TABLE IF NOT EXISTS sessions (
            cache_key TEXT PRIMARY KEY, source_sha256 TEXT NOT NULL, offset INTEGER NOT NULL,
            report TEXT NOT NULL)""")

    def close(self):
        self.db.close()

    def _session(self, src: Path, sha: str, s: Session, work: Path) -> dict:
        key = hashlib.sha256(
            json.dumps([sha, s.offset, self.versions], sort_keys=True).encode()
        ).hexdigest()
        cached = self.db.execute(
            "SELECT report FROM sessions WHERE cache_key=?", (key,)
        ).fetchone()
        target = self.cache / (key + ".arrow")
        if cached and target.is_file():
            return dict(json.loads(cached[0]), cached=True)
        h = s.headers
        report = {
            "offset": s.offset,
            "size": s.end - s.offset,
            "firmware": h.get("Firmware revision"),
            "board": h.get("Board information"),
            "craft": h.get("Craft name"),
            "parameters": parameters(s),
            "cached": False,
        }
        if s.data_start >= s.end or "time" not in s.names:
            return dict(report, status="error", error="missing header or data")
        # A single-session snapshot already provides a private decoder input.
        local = (
            src
            if s.offset == 0 and s.end == src.stat().st_size
            else work / f"{s.offset}.bbl"
        )
        temp = local.with_suffix(".arrow")
        if local != src:
            extract(src, s, local)
        try:
            with local.open("rb") as f:
                f.seek(s.data_start - s.offset)
                if f.read(12).startswith(b"E\xffEnd of log"):
                    return dict(report, status="empty", frames=0)
            report.update(
                decode_session(
                    local,
                    s,
                    self.exe,
                    temp,
                    audit=self.versions["audit"],
                    legacy=(self.versions["reference"] or {}).get("sha256")
                    == LEGACY_SHA256,
                )
            )
            report["arrow"] = target.name
            temp.replace(target)
            with self.db:
                self.db.execute(
                    "INSERT OR REPLACE INTO sessions VALUES (?,?,?,?)",
                    (key, sha, s.offset, json.dumps(report)),
                )
            return report
        except (ValueError, RuntimeError, pa.ArrowException) as exc:
            return dict(report, status="error", error=str(exc))
        finally:
            if local != src:
                local.unlink(missing_ok=True)
            temp.unlink(missing_ok=True)

    def import_file(self, path: Path, seen: set[str] | None = None) -> dict:
        if path.suffix.lower() not in {".bbl", ".bfl"}:
            raise ValueError("expected .BBL or .BFL")
        with tempfile.TemporaryDirectory(dir=self.cache) as directory:
            work = Path(directory)
            src = work / "source.bbl"
            sha = snapshot(path, src)
            if seen is not None and sha in seen:
                return {"file": path.name, "sha256": sha, "duplicate": True}
            records = [
                dict(self._session(src, sha, s, work), index=i)
                for i, s in enumerate(sessions(src), 1)
            ]
            return {"file": path.name, "sha256": sha, "sessions": records}
