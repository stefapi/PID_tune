"""Publish text exports only after the entire file closes successfully."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import IO

from pid_tune import i18n


@contextmanager
def atomic_text(
    target: Path, cancelled: Callable[[], bool] = lambda: False
) -> Iterator[IO[str]]:
    # The temporary file must be on the destination volume and closed before
    # replacement on Windows. Also clean up if flushing buffered data fails.
    temp = None
    try:
        with NamedTemporaryFile(
            mode="w", dir=target.parent, encoding="utf-8", newline="", delete=False
        ) as stream:
            temp = Path(stream.name)
            yield stream
        if cancelled():
            raise InterruptedError(i18n.text("Export cancelled"))
        temp.replace(target)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
