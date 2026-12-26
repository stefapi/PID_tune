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
    Comparison,
    audit_candidate,
    compare_sample,
    identity,
    legacy_copy,
    load_orange,
    physical,
    reference,
)
from .headers import Session, parameters, sessions
from .timeline import timeline

CACHE_VERSION = 4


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
    path: Path, session: Session, exe: Path, output: Path, *, audit=False, legacy=False
) -> dict:
    if "time" not in session.names or len(set(session.names)) != len(session.names):
        raise ValueError("missing time or duplicate field")
    with contextlib.ExitStack() as stack:
        verifier = None
        adaptations: dict = {}
        events = []
        if audit:
            candidate = path.with_suffix(".orange.arrow")
            stack.callback(candidate.unlink, missing_ok=True)
            try:
                events = audit_candidate(path, session, candidate)
            except (
                ArithmeticError,
                LookupError,
                TypeError,
                RuntimeError,
                ValueError,
            ) as exc:
                raise ValueError(f"Orangebox audit failed: {exc}") from exc
            raw = stack.enter_context(pa.memory_map(str(candidate), "r"))
            verifier = Comparison(pa.ipc.open_file(raw).read_all(), session)
        source_path = (
            legacy_copy(path, session, events, adaptations) if legacy else path
        )
        if legacy:
            stack.callback(source_path.unlink, missing_ok=True)
        batches = stack.enter_context(
            contextlib.closing(reference(source_path, exe, session))
        )
        writer = None
        for batch in batches:
            if verifier:
                batch = verifier.add(batch)
            normalized = physical(batch, session)
            if writer is None:
                if not verifier:
                    comparison = compare_sample(
                        path, session, pa.Table.from_batches([batch])
                    )
                writer = stack.enter_context(
                    pa.ipc.new_file(str(output), normalized.schema)
                )
            writer.write_batch(normalized)
        if writer is None:
            raise ValueError("no main frames")
        if verifier:
            comparison = verifier.report(True)
    with pa.memory_map(str(output), "r") as source:
        table = pa.ipc.open_file(source).read_all()
        result = timeline(table, session)
        result["fields"] = {
            field.name: {k.decode(): v.decode() for k, v in field.metadata.items()}
            for field in table.schema
        }
    result["reference_adaptations"] = adaptations
    result["orangebox_audit" if audit else "orangebox_sample"] = comparison
    if comparison["status"] not in {"sample_agrees", "full_agreement"}:
        result["warnings"].append("decoder_disagreement")
    result["capabilities"] = {
        "inspect": True,
        "clock_valid": not {"invalid_clock", "unexpected_sample_rate"}.intersection(
            result["warnings"]
        ),
        "chirp_detection": result["chirp"] is not None,
        "setpoint_xyz": all(f"setpoint[{i}]" in result["fields"] for i in range(3)),
        # Independent qualification of the production decoder is still pending.
        "tuning": False,
    }
    result["status"] = "partial" if result["warnings"] else "decoded"
    return result


class Library:
    def __init__(self, cache: Path, exe: Path, *, audit: bool | None = None):
        self.cache = cache.resolve()
        self.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.exe = exe.resolve()
        decoder = identity(self.exe)
        self.versions = {
            "core": __version__,
            "audit": decoder.get("sha256") == LEGACY_SHA256 if audit is None else audit,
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
        local = work / f"{s.offset}.bbl"
        temp = local.with_suffix(".arrow")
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
                    legacy=self.versions["reference"].get("sha256") == LEGACY_SHA256,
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
            local.unlink(missing_ok=True)
            temp.unlink(missing_ok=True)

    def import_file(self, path: Path, seen: set[str] | None = None) -> dict:
        if path.suffix.lower() not in {".bbl", ".bfl"}:
            raise ValueError("expected .BBL or .BFL")
        with tempfile.TemporaryDirectory(dir=self.cache) as directory:
            work = Path(directory)
            src = work / "source.bin"
            sha = snapshot(path, src)
            if seen is not None and sha in seen:
                return {"file": path.name, "sha256": sha, "duplicate": True}
            records = [
                dict(self._session(src, sha, s, work), index=i)
                for i, s in enumerate(sessions(src), 1)
            ]
            return {"file": path.name, "sha256": sha, "sessions": records}
