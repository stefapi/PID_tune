"""Import flights, qualify sessions and publish successful results atomically."""

import contextlib
import sqlite3
import subprocess
import tempfile
from collections.abc import Callable, Collection
from pathlib import Path

import pyarrow as pa

from . import __version__
from .analysis.capabilities import capabilities
from .analysis.sensitivity import MOTORS
from .analysis.timeline import COLUMNS, GYROS, summarize
from .blackbox.audit import LEGACY_SHA256, compare_reference, identity, legacy_copy
from .blackbox.decode import orange_blocks, physical
from .blackbox.firmware import ADVISOR_FAMILIES
from .blackbox.headers import Session, parameters, sessions, start_datetime
from .blackbox.orangebox import Parser
from .blackbox.orangebox import __version__ as orange_version
from .blackbox.settings import DICTIONARY_VERSION
from .storage.arrow import projected_batches, write_batches
from .storage.cache import CACHE_VERSION, SessionCache, extract, snapshot


class ImportCancelled(Exception):
    """Cooperative cancellation from an interactive client."""


def write_orange(
    path: Path,
    session: Session,
    output: Path,
    raw: Path | None,
    check: Callable[[], None],
) -> tuple[list, list, bool]:
    parser = Parser.load(str(path))

    def blocks():
        for batch in orange_blocks(parser, session):
            check()
            yield batch

    write_batches(
        blocks(),
        output,
        lambda batch: physical(batch, session),
        raw,
    )
    events = [
        {
            "type": int(kind),
            "start": start,
            "end": end,
            "frame": frame,
            "data": event.data,
        }
        for (kind, start, end), frame, event in zip(
            parser.event_ranges, parser.event_frames, parser.events, strict=True
        )
    ]
    return events, parser.damage, parser.complete


def decode_session(
    path: Path,
    session: Session,
    exe: Path | None,
    output: Path,
    *,
    settings: dict,
    progress: Callable[[str], None],
    check: Callable[[], None],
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
            events, damage, complete = write_orange(path, session, output, raw, check)
        except (
            ArithmeticError,
            LookupError,
            TypeError,
            RuntimeError,
            ValueError,
            StopIteration,
        ) as exc:
            raise ValueError(f"Orangebox: {exc}") from exc
        progress("analyzing")
        if exe and raw and damage:
            comparison = {"status": "skipped_corrupt_input"}
        elif exe and raw:
            source_path = (
                legacy_copy(
                    path,
                    session,
                    [(e["type"], e["start"], e["end"]) for e in events],
                    adaptations,
                )
                if legacy
                else path
            )
            if legacy:
                stack.callback(source_path.unlink, missing_ok=True)
            with pa.memory_map(str(raw), "r") as source:
                candidate = pa.ipc.open_file(source).read_all()
                comparison = compare_reference(
                    source_path, session, exe, candidate, audit
                )
    cuts = {item["frame"] for item in damage if item["recovered"]}
    columns = (
        COLUMNS + GYROS + MOTORS if session.family in ADVISOR_FAMILIES else COLUMNS
    )
    with projected_batches(output, columns) as (schema, batches):

        def checked_batches():
            for batch in batches():
                check()
                yield batch

        result = summarize(checked_batches, schema.names, session, cuts, events)
        result["fields"] = {
            field.name: {k.decode(): v.decode() for k, v in field.metadata.items()}
            for field in schema
        }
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
        {
            "type": e["type"],
            "offset": session.data_start + e["start"],
            "bytes": e["end"] - e["start"],
            "frame": e["frame"],
            "data": e["data"],
        }
        for e in events
    ]
    if comparison is not None:
        result["reference_adaptations"] = adaptations
        result["orangebox_audit" if audit else "orangebox_sample"] = comparison
        if comparison["status"] == "skipped_corrupt_input":
            result["warnings"].append("comparison_skipped")
        elif comparison["status"] not in {"sample_agrees", "full_agreement"}:
            result["warnings"].append("decoder_disagreement")
    for state in ("invalid", "ambiguous"):
        if any(setting["state"] == state for setting in settings.values()):
            result["warnings"].append(state + "_parameter")
    result["capabilities"] = capabilities(result, settings, session.family)
    result["status"] = "partial" if result["warnings"] else "decoded"
    return result


class Library:
    def __init__(
        self,
        cache: Path,
        exe: Path | None = None,
        *,
        audit: bool | None = None,
        cancelled: Callable[[], bool] | None = None,
    ):
        if audit is not None and exe is None:
            raise ValueError("comparison requires a reference decoder")
        self.cancelled = cancelled
        self.exe = exe.resolve() if exe else None
        decoder = identity(self.exe) if self.exe else None
        self.versions: dict = {
            "core": __version__,
            "primary": "orangebox",
            "audit": (True if audit is None else audit) if decoder else None,
            "cache": CACHE_VERSION,
            "dictionary": DICTIONARY_VERSION,
            "reference": decoder,
            "orangebox": orange_version,
        }
        self.cache = SessionCache(cache)

    def _check(self):
        if self.cancelled and self.cancelled():
            raise ImportCancelled

    def close(self):
        self.cache.close()

    def _session(
        self,
        src: Path,
        sha: str,
        s: Session,
        work: Path,
        progress: Callable[[str], None],
    ) -> dict:
        target = self.cache.target(sha, s.offset, self.versions)
        try:
            cached = self.cache.get(target)
        except (OSError, sqlite3.Error) as exc:
            return {"status": "error", "error": f"cache read: {exc}"}
        if cached is not None:
            return cached
        h = s.headers
        report: dict = {
            "offset": s.offset,
            "size": s.end - s.offset,
            "firmware": h.get("Firmware revision"),
            "board": h.get("Board information"),
            "craft": h.get("Craft name"),
            "start_datetime": start_datetime(s),
            "family": s.family,
            "parameters": parameters(s),
            "cached": False,
        }
        if s.data_start >= s.end or "time" not in s.names:
            return dict(
                report,
                status="error",
                error="missing header or data",
            )
        # A single-session snapshot already provides a private decoder input.
        local = (
            src
            if s.offset == 0 and s.end == src.stat().st_size
            else work / f"{s.offset}.bbl"
        )
        temp = local.with_suffix(".arrow")
        try:
            if local != src:
                extract(src, s.offset, s.end, local)
            with local.open("rb") as f:
                f.seek(s.data_start - s.offset)
                if f.read(12).startswith(b"E\xffEnd of log"):
                    return dict(report, status="empty", frames=0)
            decoded = decode_session(
                local,
                s,
                self.exe,
                temp,
                settings=report["parameters"],
                progress=progress,
                check=self._check,
                audit=self.versions["audit"],
                legacy=(self.versions["reference"] or {}).get("sha256")
                == LEGACY_SHA256,
            )
            ready = {**report, **decoded, "arrow": target.name}
            self._check()
            self.cache.publish(temp, target, sha, s.offset, ready)
            return ready
        except (
            ValueError,
            RuntimeError,
            pa.ArrowException,
            sqlite3.Error,
            OSError,
            subprocess.SubprocessError,
        ) as exc:
            return dict(report, status="error", error=str(exc))
        finally:
            if local != src:
                local.unlink(missing_ok=True)
            temp.unlink(missing_ok=True)

    def _import_into(
        self,
        path: Path,
        record: dict,
        seen: Collection[str],
        progress: Callable[[dict], None] | None,
    ) -> None:
        def notify(status: str, session: dict | None = None):
            if progress:
                event = {"file": path.name, "status": status}
                if "index" in record:
                    event["index"] = record["index"]
                if session is not None:
                    event["session"] = session["index"]
                    if status == "pending":
                        h = found[session["index"] - 1].headers
                        event["header"] = " · ".join(
                            filter(
                                None,
                                (
                                    h.get("Craft name"),
                                    h.get("Board information"),
                                    h.get("Firmware revision"),
                                ),
                            )
                        )
                    event["cached"] = session.get("cached", False)
                progress(event)

        if path.suffix.lower() not in {".bbl", ".bfl"}:
            raise ValueError("expected .BBL or .BFL")
        self._check()
        notify("snapshot")
        with tempfile.TemporaryDirectory(dir=self.cache.path) as directory:
            work = Path(directory)
            src = work / "source.bbl"
            sha = snapshot(path, src)
            record["sha256"] = sha
            record["size"] = src.stat().st_size
            if sha in seen:
                record["duplicate"] = True
                notify("duplicate")
                return
            found = list(sessions(src))
            entries: list[dict] = [
                {
                    "index": i,
                    "offset": s.offset,
                    "size": s.end - s.offset,
                    "status": "pending",
                }
                for i, s in enumerate(found, 1)
            ]
            record["sessions"] = entries
            for entry in entries:
                notify("pending", entry)
            for s, entry in zip(found, entries, strict=True):

                def advance(status: str, current: dict = entry):
                    current["status"] = status
                    notify(status, current)

                try:
                    advance("reading")
                    self._check()
                    entry.update(self._session(src, sha, s, work, advance))
                except KeyboardInterrupt, ImportCancelled:
                    entry["status"] = "cancelled"
                    notify("cancelled", entry)
                    raise
                notify(entry["status"], entry)

    def import_file(self, path: Path, seen: set[str] | None = None) -> dict:
        record = {"file": path.name}
        self._import_into(path, record, seen or set(), None)
        return record

    def import_batch(
        self, paths: list[Path], progress: Callable[[dict], None] | None = None
    ) -> dict:
        """Keep completed records on SIGINT, including earlier sessions of the current file."""
        files: list[dict] = [
            {"index": i, "file": p.name, "status": "pending"}
            for i, p in enumerate(paths, 1)
        ]
        seen: dict[str, int] = {}
        status = "completed"
        for path, record in zip(paths, files, strict=True):
            try:
                self._import_into(path, record, seen, progress)
                sha = record["sha256"]
                if record.get("duplicate"):
                    record.update(status="duplicate", duplicate_of=seen[sha])
                    continue
                seen[sha] = record["index"]
                if any(s["status"] == "error" for s in record["sessions"]):
                    record["status"] = "error"
                    status = "error"
                else:
                    record["status"] = "completed"
            except (
                OSError,
                ValueError,
                sqlite3.Error,
                subprocess.SubprocessError,
            ) as exc:
                record.update(status="error", error=str(exc))
                status = "error"
                if progress:
                    progress(
                        {
                            "index": record["index"],
                            "file": path.name,
                            "status": "error",
                            "error": str(exc),
                        }
                    )
            except KeyboardInterrupt, ImportCancelled:
                record["status"] = "cancelled"
                status = "cancelled"
                break
        return {"versions": self.versions, "status": status, "files": files}
