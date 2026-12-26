# Orangebox - Cleanflight/Betaflight blackbox data parser.
# Copyright (C) 2019  Károly Kiripolszky
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

import logging
from collections.abc import Iterator
from typing import BinaryIO

from .decoders import decoder_map
from .predictors import predictor_map
from .tools import _trycast
from .types import FieldDef, FrameType, Headers

BLOCK_SIZE = 256 * 1024

_log = logging.getLogger(__name__)


class Reader:
    """Implements a file-like object for reading a flight log and store the raw data in a structured way. Does not do
    any real parsing, the iterator just yields bytes.

    .. todo:: Detecting and informing the user about possible file corruption (missing headers, etc.)
    """

    def __init__(self, path: str, log_index: int | None = None):
        """
        :param path: Path to a log file
        :param log_index: Session index within log file. If set to `None` (the default) there will be no session selected and headers and frame data won't be read until the first call to `.set_log_index()`.
        """
        self._headers = {}  # type: Headers
        self._field_defs = {}  # type: dict[FrameType, list[FieldDef]]
        self._log_index = 0
        self._header_size = 0
        self._path = path
        _log.info("Processing: " + path)
        self._frame_data_ptr = 0
        self._log_pointers = []  # type: list[int]
        self._frame_data = b""
        self._frame_data_len = 0
        with open(path, "rb") as f:
            if not f.seekable():
                msg = "Input file must be seekable"
                _log.critical(msg)
                raise OSError(msg)
            self._find_pointers(f)
        if log_index is not None:
            self.set_log_index(log_index)

    def set_log_index(self, index: int):
        """Set the current log index and read its corresponding frame data as raw bytes, plus parse the raw headers of
        the selected log.

        :param index: The selected log index
        :raise RuntimeError: If ``index`` is smaller than 1 or greater than `.log_count`
        """
        if index == self._log_index:
            return
        if index < 1 or self.log_count < index:
            raise RuntimeError(
                f"Invalid log_index: {index:d} (1 <= x < {self.log_count:d})"
            )
        self._headers.clear()
        self._field_defs.clear()
        start = self._log_pointers[index - 1]
        with open(self._path, "rb") as f:
            f.seek(start)
            self._update_headers(f)
            self._start = start + self._header_size
            end = self._log_pointers[index] if index < self.log_count else f.seek(0, 2)
            self._frame_data_len = end - self._start
        self._block_start = 0
        self._frame_data = b""
        self._log_index = index
        self._frame_data_ptr = 0
        self._build_field_defs()
        _log.info(
            f"Log #{self._log_index:d} out of {self.log_count:d} (start: 0x{start:X}, size: {self._frame_data_len:d})"
        )

    def _update_headers(self, f: BinaryIO):
        start = f.tell()
        while True:
            line = f.readline(16384)
            if not line:
                # nothing left to read
                break
            has_next = self._parse_header_line(line)
            if not has_next:
                f.seek(-len(line), 1)
                _log.debug(
                    "End of headers at {0:d} (0x{0:X}) (headers: {1:d})".format(
                        f.tell(), len(self._headers.keys())
                    )
                )
                break
        self._header_size = f.tell() - start

    def _parse_header_line(self, data: bytes) -> bool:
        """Parse a header line and return its resulting character length.

        Return None if the line cannot be parsed.
        """
        if not data.startswith(b"H "):
            # not a header line
            return False
        line = data.decode().replace("H ", "", 1)
        name, value = line.split(":", 1)
        self._headers[name.strip()] = (
            [_trycast(s.strip()) for s in value.split(",")]
            if "," in value
            else _trycast(value.strip())
        )
        return True

    def _find_pointers(self, f: BinaryIO):
        start = f.tell()
        marker = b"H Product:Blackbox flight data recorder by Nicholas Sherlock"
        tail = b""
        while True:
            chunk = f.read(BLOCK_SIZE)
            if not chunk:
                break
            content = tail + chunk
            pos = content.find(marker)
            while pos >= 0:
                self._log_pointers.append(start - len(tail) + pos)
                pos = content.find(marker, pos + len(marker))
            start += len(chunk)
            tail = content[1 - len(marker) :]

    def _build_field_defs(self):
        """Use the read headers to populate the `field_defs` property."""
        headers = self._headers
        field_defs = self._field_defs
        predictors = predictor_map
        decoders = decoder_map
        for frame_type in FrameType:
            # field header format: 'Field <FrameType> <Property>'
            for header_key, header_value in headers.items():
                if "Field " + frame_type.value not in header_key:
                    # skip headers unrelated to defining fields
                    continue
                if not isinstance(header_value, list):
                    header_value = [header_value]
                if frame_type not in field_defs:
                    field_defs[frame_type] = [
                        FieldDef(frame_type) for _ in range(len(header_value))
                    ]
                if len(header_value) != len(field_defs[frame_type]):
                    raise ValueError("inconsistent field count for " + header_key)
                prop = header_key.split(" ", 2)[-1]
                if prop not in {"name", "predictor", "encoding", "signed"}:
                    raise ValueError("unsupported field definition " + header_key)
                for i, framedef_value in enumerate(header_value):
                    field_defs[frame_type][i].__dict__[prop] = framedef_value
                    if prop == "predictor":
                        if framedef_value not in predictors:
                            raise RuntimeError(
                                f"No predictor found for {framedef_value:d}"
                            )
                        else:
                            field_defs[frame_type][i].predictorfun = predictors[
                                framedef_value
                            ]
                    elif prop == "encoding":
                        if framedef_value not in decoders:
                            raise RuntimeError(
                                f"No decoder found for {framedef_value:d}"
                            )
                        else:
                            decoder = decoders[framedef_value]
                            if decoder.__name__.endswith("_versioned"):
                                # short circuit calls to versioned decoders
                                # noinspection PyArgumentList
                                decoder = decoder(headers.get("Data version"))
                            field_defs[frame_type][i].decoderfun = decoder
        if FrameType.INTER not in field_defs:
            # partial or missing header information
            return
        # copy field names from INTRA to INTER defs
        for i, fdef in enumerate(field_defs[FrameType.INTER]):
            fdef.name = field_defs[FrameType.INTRA][i].name

    @property
    def log_index(self) -> int:
        """Return the currently set log index. May return 0 if `.set_log_index()` haven't been called yet.

        :type: int
        """
        return self._log_index

    @property
    def log_count(self) -> int:
        """The number of logs in the current file.

        :type: int
        """
        return len(self._log_pointers)

    @property
    def log_pointers(self) -> list[int]:
        """List of byte pointers to the start of each log file, including headers.

        :type: List[int]
        """
        return list(self._log_pointers)

    @property
    def headers(self) -> Headers:
        """Dict of parsed headers.

        :type: dict
        """
        return dict(self._headers)

    @property
    def field_defs(self) -> dict[FrameType, list[FieldDef]]:
        """Dict of built field definitions.

        :type: dict
        """
        return dict(self._field_defs)

    def _refill(self):
        self._block_start += self._frame_data_ptr
        self._frame_data_ptr = 0
        remaining = self._frame_data_len - self._block_start
        if remaining <= 0:
            self._frame_data = b""
            raise StopIteration
        with open(self._path, "rb") as source:
            source.seek(self._start + self._block_start)
            self._frame_data = source.read(min(BLOCK_SIZE, remaining))
        if not self._frame_data:
            raise StopIteration

    def take_single_byte_values(self, count: int) -> bytes | None:
        """Consume a run only if all varints fit in one byte in this block."""
        end = self._frame_data_ptr + count
        chunk = self._frame_data[self._frame_data_ptr : end]
        if len(chunk) != count or not chunk.isascii():
            return None
        self._frame_data_ptr = end
        return chunk

    def value(self) -> int:
        if self._frame_data_ptr >= len(self._frame_data):
            self._refill()
        return self._frame_data[self._frame_data_ptr]

    def has_subsequent(self, data: bytes) -> bool:
        if self._frame_data_ptr + len(data) > len(self._frame_data):
            self._refill()
        return (
            self._frame_data[self._frame_data_ptr : self._frame_data_ptr + len(data)]
            == data
        )

    def tell(self) -> int:
        return self._block_start + self._frame_data_ptr

    def seek(self, n: int):
        if not 0 <= n <= self._frame_data_len:
            raise ValueError("outside session")
        if not self._block_start <= n <= self._block_start + len(self._frame_data):
            self._block_start = n
            self._frame_data = b""
        self._frame_data_ptr = n - self._block_start

    def next_intra(self, start: int) -> int:
        """Find the next possible I frame without decoding garbage byte by byte."""
        self.seek(start)
        while self.tell() < len(self):
            if self._frame_data_ptr >= len(self._frame_data):
                self._refill()
            index = self._frame_data.find(b"I", self._frame_data_ptr)
            if index >= 0:
                self._frame_data_ptr = index
                break
            self._frame_data_ptr = len(self._frame_data)
        return self.tell()

    def __iter__(self) -> Iterator[int]:
        return self

    def __next__(self) -> int:
        if self._frame_data_ptr >= len(self._frame_data):
            self._refill()
        byte = self._frame_data[self._frame_data_ptr]
        self._frame_data_ptr += 1
        return byte

    def __len__(self) -> int:
        return self._frame_data_len
