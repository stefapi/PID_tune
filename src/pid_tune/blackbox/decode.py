"""Decode Blackbox data into named, normalized Arrow batches."""

import itertools
from collections.abc import Iterator

import pyarrow as pa

from .headers import Session, scale
from .orangebox import Parser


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


def orange_blocks(
    parser: Parser, session: Session, block_size: int = 4096
) -> Iterator[pa.RecordBatch]:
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
