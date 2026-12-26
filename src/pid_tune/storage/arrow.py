"""Arrow IPC storage. Readers are valid only inside their context manager."""

from collections.abc import Callable, Iterable, Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

import pyarrow as pa


def write_batches(
    batches: Iterable[pa.RecordBatch],
    output: Path,
    normalize: Callable[[pa.RecordBatch], pa.RecordBatch],
    raw: Path | None = None,
) -> None:
    """Persist normalized signals and optionally retain raw integers for an audit."""
    with ExitStack() as stack:
        writer = None
        raw_writer = None
        for batch in batches:
            normalized = normalize(batch)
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


@contextmanager
def projected_batches(path: Path, columns: list[str]):
    """Expose the complete schema and a repeatable scan of selected columns."""
    with pa.OSFile(str(path), "rb") as source:
        schema = pa.ipc.open_file(source).schema
        selected = [i for i, name in enumerate(schema.names) if name in columns]
        reader = pa.ipc.open_file(
            source,
            options=pa.ipc.IpcReadOptions(included_fields=selected, use_threads=False),
        )

        def batches() -> Iterator[pa.RecordBatch]:
            for i in range(reader.num_record_batches):
                yield reader.get_batch(i)

        yield schema, batches
