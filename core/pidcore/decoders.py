"""Orangebox streaming output and optional CLI comparison on private copies."""

import hashlib
import importlib.util
import itertools
import subprocess
import sys
import tempfile
from collections.abc import Generator, Iterator
from pathlib import Path

import numpy as np
import pyarrow as pa
from pyarrow import csv

from .headers import Session, scale

ORANGE = Path(__file__).resolve().parents[2] / "pid_tune" / "orangebox"
OPTIONS = (
    "--stdout",
    "--unit-flags",
    "raw",
    "--unit-amperage",
    "raw",
    "--unit-vbat",
    "raw",
)


def identity(executable: Path) -> dict:
    output = subprocess.run(
        [executable, "--help"], capture_output=True, timeout=5, check=False
    )
    banner = (output.stdout + output.stderr).decode(errors="replace").splitlines()
    if not banner or "Blackbox flight log decoder" not in banner[0]:
        raise ValueError("unrecognized blackbox_decode executable")
    return {
        "version": banner[0],
        "sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
        "arguments": list(OPTIONS),
    }


def reference(
    path: Path, executable: Path, session: Session
) -> Generator[pa.RecordBatch, None, None]:
    with (
        tempfile.TemporaryFile() as err,
        subprocess.Popen(
            [executable, *OPTIONS, path],
            cwd=path.parent,
            stdout=subprocess.PIPE,
            stderr=err,
        ) as proc,
    ):
        assert proc.stdout is not None
        try:
            names = [
                v.strip().removesuffix(" (us)")
                for v in proc.stdout.readline().decode().split(",")
            ]
            if "time" not in names or not set(session.names).issubset(names):
                raise ValueError("decoder did not return the declared columns")
            fields = session.names
            types = {n: pa.int64() for n in fields}
            # The decoder may also add synthetic columns, e.g. energyCumulative.
            while chunk := proc.stdout.read(2**20):
                if not chunk.endswith(b"\n"):
                    chunk += proc.stdout.readline()
                table = csv.read_csv(
                    pa.BufferReader(chunk),
                    read_options=csv.ReadOptions(column_names=names, use_threads=False),
                    convert_options=csv.ConvertOptions(
                        column_types=types, include_columns=fields
                    ),
                )
                yield from table.to_batches()
            if proc.wait() != 0:
                raise ValueError(f"decoder exited with status {proc.returncode}")
        finally:
            if proc.poll() is None:
                proc.kill()


def physical(batch: pa.RecordBatch, session: Session) -> pa.RecordBatch:
    columns = []
    fields = []
    for name, array in zip(batch.schema.names, batch.columns):
        factor, unit = scale(name, session)
        if factor != 1:
            array = pa.array(array.to_numpy() * factor)
        fields.append(
            pa.field(
                name, array.type, metadata={"unit": unit, "raw_scale": str(factor)}
            )
        )
        columns.append(array)
    return pa.RecordBatch.from_arrays(columns, schema=pa.schema(fields))


def load_orange():
    # Avoid importing the legacy package initializer (Tk and matplotlib).
    name = "_pidcore_orangebox"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, ORANGE / "__init__.py")
        if spec is None or spec.loader is None:
            raise ImportError("Orangebox unavailable")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


def orange_blocks(
    path: Path, session: Session, block_size: int = 512, *, parser=None
) -> Iterator[pa.RecordBatch]:
    if parser is None:
        parser = load_orange().Parser.load(str(path))
    # Orangebox appends slow fields directly to I/P frames, before GPS fields.
    rows = (frame.data for frame in parser.frames() if frame.type.value in {"I", "P"})
    names = session.names
    while group := list(itertools.islice(rows, block_size)):
        # Transpose once. Slow fields are absent until the first valid S frame.
        columns = [
            pa.array(col, type=pa.int64()) for col in itertools.zip_longest(*group)
        ]
        columns.extend(
            pa.nulls(len(group), type=pa.int64())
            for _ in range(len(names) - len(columns))
        )
        yield pa.record_batch(columns, names=names)


LEGACY_SHA256 = "95bfe9382c03c46c840ff1326a254122f7d2fef5fbef2fafe466774ae15ba1e5"


def legacy_copy(path: Path, session: Session, events: list, details: dict) -> Path:
    """Adapt only the private input of the known 2019 binary."""
    import re
    from shutil import copyfileobj

    out = path.with_suffix(".compat.bbl")
    size = session.data_start - session.offset
    with path.open("rb") as src, out.open("xb") as dest:
        header = src.read(size)
        interval = session.headers.get("P interval", "")
        if session.family == "2025.12.x" and interval.isdigit() and int(interval) > 0:
            header, count = re.subn(
                rb"(?m)^H P interval:[ \t]*([0-9]+)(?=\r?$)",
                rb"H P interval:1/\1",
                header,
            )
            if count != 1:
                raise ValueError("ambiguous P interval")
            details["p_interval"] = "1/" + interval
        dest.write(header)
        for kind, start, end in events:
            if kind not in (15, 30):
                continue
            length = size + start - src.tell()
            if (
                length < 0
                or end <= start + 2
                or size + end > session.end - session.offset
            ):
                raise ValueError("invalid event range")
            dest.write(src.read(length))
            if src.read(2) != bytes((69, kind)):
                raise ValueError("invalid event marker")
            src.seek(size + end)
            details.setdefault("excluded_events", []).append(
                {
                    "type": int(kind),
                    "offset": session.data_start + start,
                    "bytes": end - start,
                }
            )
        copyfileobj(src, dest)
    return out


class Comparison:
    """Match exact integer timestamps once, across arbitrary CSV batch boundaries."""

    def __init__(self, candidate: pa.Table, session: Session):
        self.data = candidate
        self.times = candidate.column("time").to_numpy()
        if np.any(np.diff(self.times) <= 0):
            raise ValueError("non-monotone Orangebox clock")
        self.slow = set(session.headers.get("Field S name", "").split(","))
        self.last = None
        self.common = 0
        self.total = 0
        self.bad: dict[str, int] = {}
        self.unknown: dict[str, int] = {}
        self.invalid = False

    def add(self, batch: pa.RecordBatch) -> pa.RecordBatch:
        ts = batch.column("time").to_numpy()
        self.total += len(ts)
        if (self.last is not None and ts[0] <= self.last) or np.any(np.diff(ts) <= 0):
            self.invalid = True
        self.last = ts[-1]
        if self.invalid:
            return batch
        left, right = np.searchsorted(self.times, [ts[0], ts[-1]], side="left")
        right = min(len(self.times), right + 1)
        if left == right:
            return batch
        times = self.times[left:right]
        idx = np.searchsorted(times, ts)
        matches = (idx < len(times)) & (times[idx.clip(max=len(times) - 1)] == ts)
        self.common += int(matches.sum())
        for name in batch.schema.names:
            a_source = batch.column(name).to_numpy()
            a = a_source[matches]
            b = (
                self.data.column(name)
                .slice(left, right - left)
                .to_numpy()[idx[matches]]
            )
            bad = a != b
            if name in self.slow:
                # The C decoder pads the period before the first S frame with zero.
                absent = np.isnan(b) & (a == 0)
                if absent.any():
                    self.unknown[name] = self.unknown.get(name, 0) + int(absent.sum())
                    bad &= ~absent
                    # Keep missing S data distinct from a measured zero in Arrow.
                    mask = np.zeros(len(ts), dtype=bool)
                    mask[matches] = absent
                    batch = batch.set_column(
                        batch.schema.get_field_index(name),
                        name,
                        pa.array(a_source, mask=mask),
                    )
            if bad.any():
                self.bad[name] = self.bad.get(name, 0) + int(bad.sum())

        return batch

    def report(self, full: bool) -> dict:
        missing = len(self.times) - self.common
        extra = self.total - self.common
        status = "full_agreement" if full else "sample_agrees"
        if self.invalid:
            status = "invalid_reference_clock"
        elif self.bad or missing or extra:
            status = "different"
        return {
            "status": status,
            "candidate_frames": len(self.times),
            "reference_frames": self.total,
            "common_frames": self.common,
            "candidate_only": missing,
            "reference_only": extra,
            "mismatches": self.bad,
            "unobserved_slow": self.unknown,
        }


def write_orange(
    path: Path, session: Session, output: Path, raw: Path | None
) -> tuple[list, list, bool]:
    """Persist only Orangebox data. Retain raw integers temporarily for an audit."""
    from contextlib import ExitStack

    parser = load_orange().Parser.load(str(path))
    with ExitStack() as stack:
        writer = None
        raw_writer = None
        for batch in orange_blocks(path, session, 4096, parser=parser):
            normalized = physical(batch, session)
            if writer is None:
                writer = stack.enter_context(
                    pa.ipc.new_file(str(output), normalized.schema)
                )
                if raw is not None:
                    raw_writer = stack.enter_context(
                        pa.ipc.new_file(str(raw), batch.schema)
                    )
            writer.write_batch(normalized)
            if raw_writer is not None:
                raw_writer.write_batch(batch)
        if writer is None:
            raise ValueError("no main frames")
    return parser.event_ranges, parser.damage, parser.complete


def compare_reference(
    path: Path, session: Session, exe: Path, candidate: pa.Table, full: bool
) -> dict:
    from contextlib import closing

    if not full:
        candidate = candidate.slice(0, 512)
    comparison = Comparison(candidate, session)
    with closing(reference(path, exe, session)) as batches:
        for batch in batches:
            if not full:
                ts = batch.column("time").to_numpy()
                stop = int(np.searchsorted(ts, comparison.times[-1], side="right"))
                if stop:
                    comparison.add(batch.slice(0, stop))
                if ts[-1] >= comparison.times[-1]:
                    break
            else:
                comparison.add(batch)
    return comparison.report(full)
