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

from .context import Context
from .decoders import _signed_vb
from .events import event_map
from .reader import Reader
from .types import Event, EventType, FieldDef, Frame, FrameType, Headers

_log = logging.getLogger(__name__)
# ZigZag decoding of single-byte residuals (0, -1, 1, -2, ...).
_SIGNED = tuple((n >> 1) ^ -(n & 1) for n in range(128))


class Parser:
    """Parse and iterate over decoded frames."""

    def __init__(self, reader: Reader):
        """
        :param reader: The `.Reader` used to iterate over the relevant bits of bytes
        :type reader: Reader
        """
        self._reader = reader
        self._events = []  # type: list[Event]
        self._headers = {}  # type: Headers
        self._field_names = []  # type: list[str]
        self._end_of_log = False
        self._ctx: Context
        self.set_log_index(reader.log_index)

    def set_log_index(self, index: int):
        """Select a log by index within the file. Calling this method will set the new index for the underlying
        `.Reader` object and also update the header information as a side effect. The state of the parser will be reset.

        The first index is 1. You can get the maximum number of logs from `.Reader.log_count`.

        See also `.Reader.set_log_index()`.

        :param index: The selected log index
        """
        self._events = []
        self.damage: list[dict] = []
        self.event_frames: list[int] = []
        self.event_ranges: list[
            tuple[EventType, int, int]
        ] = []  # (type, start, end) relative to frame data
        self._end_of_log = False
        reader = self._reader
        reader.set_log_index(index)
        self._headers = {k: v for k, v in reader.headers.items() if "Field" not in k}
        self._ctx = Context(self._headers, reader.field_defs)
        self._field_names = []
        for fields in reader.field_defs.values():
            for field in fields:
                if field.name is not None and field.name not in self._field_names:
                    self._field_names.append(field.name)

    @staticmethod
    def load(path: str, log_index: int = 1) -> Parser:
        """Factory method to create a parser for a log file.

        :param path: Path to blackbox log file
        :param log_index: Index within log file (defaults to 1)
        :rtype: Parser
        """
        return Parser(Reader(path, log_index))

    def frames(self) -> Iterator[Frame]:
        """Resume only from an independently decodable I frame after damage."""
        defs = self._reader.field_defs
        reader = self._reader
        ctx = self._ctx
        types = {ord(t.value): t for t in defs}
        types[ord("E")] = FrameType.EVENT
        last_slow: tuple = ()
        main_count = 0
        last_time = None
        damage = None
        names = [field.name for field in defs[FrameType.INTRA]]
        time_index = names.index("time")
        loop_index = names.index("loopIteration") if "loopIteration" in names else None
        plan = None
        if loop_index == 0 and time_index == 1:
            plan = self._inter_plan(defs.get(FrameType.INTER, []))
        while reader.tell() < len(reader):
            start = reader.tell()
            try:
                ftype = types.get(next(reader))
                if ftype is None:
                    raise ValueError("invalid frame marker")
                ctx.frame_type = ftype
                if ftype == FrameType.EVENT:
                    if not self._parse_event_frame(reader):
                        raise ValueError("unknown event")
                    self.event_frames.append(main_count)
                    if main_count and self._events[-1].type == EventType.LOGGING_RESUME:
                        last_slow = ()
                    ctx.read_frame_count += 1
                    if self._end_of_log:
                        break
                    continue
                if ftype == FrameType.INTER:
                    if ctx.last_iter < 0:
                        raise ValueError("P without I")
                    if plan:
                        frame = self._parse_inter(plan, reader)
                    else:
                        frame = self._parse_frame(defs[ftype], reader)
                else:
                    frame = self._parse_frame(defs[ftype], reader)

                if reader.tell() < len(reader) and reader.value() not in types:
                    raise ValueError("invalid frame boundary")
                if ftype == FrameType.SLOW:
                    last_slow = frame.data
                    ctx.read_frame_count += 1
                    continue
                if ftype in (FrameType.GPS, FrameType.GPS_HOME):
                    ctx.add_frame(frame)
                    ctx.read_frame_count += 1
                    yield frame
                    continue

                iteration = (
                    frame.data[loop_index] if loop_index is not None else main_count
                )
                time = frame.data[time_index]
                if damage is not None:
                    # An ASCII I may also occur inside arbitrary field data.
                    if (
                        ftype != FrameType.INTRA
                        or loop_index is None
                        or iteration % ctx.i_interval
                        or (last_time is not None and time <= last_time)
                        or iteration <= ctx.last_iter
                    ):
                        raise ValueError("implausible recovery anchor")
                    damage.update(end=start, recovered=True)
                    damage = None
                if (
                    ftype == FrameType.INTER
                    and last_time is not None
                    and time <= last_time
                ):
                    raise ValueError("invalid predicted clock")
            except (StopIteration, ValueError, IndexError, KeyError) as exc:
                if damage is None:
                    damage = {
                        "start": start,
                        "end": len(reader),
                        "frame": main_count,
                        "reason": str(exc) or "truncated frame",
                        "recovered": False,
                    }
                    self.damage.append(damage)
                    ctx.invalid_frame_count += 1
                    last_slow = ()
                    ctx.gps_home = ()
                reader.next_intra(start + 1)
                continue

            ctx.last_iter = iteration
            last_time = time
            ctx.read_frame_count += 1
            ctx.add_frame(frame)
            main_count += 1
            yield Frame(ftype, frame.data + last_slow) if last_slow else frame

    @staticmethod
    def _inter_plan(fields):
        """Group consecutive signed residuals with the same prediction."""
        if len(fields) < 2 or [(f.encoding, f.predictor) for f in fields[:2]] != [
            (9, 6),
            (0, 2),
        ]:
            return None
        plan = []
        i = 2
        while i < len(fields):
            field = fields[i]
            end = i + 1
            if field.encoding == 0 and field.predictor in (1, 3):
                while (
                    end < len(fields)
                    and fields[end].encoding == 0
                    and fields[end].predictor == field.predictor
                ):
                    end += 1
                plan.append((i, end, field.predictor, None))
            else:
                if field.encoding in (7, 8):
                    end = i + (3 if field.encoding == 7 else 4)
                elif field.encoding == 6:
                    while end < min(i + 8, len(fields)) and fields[end].encoding == 6:
                        end += 1
                else:
                    return None
                if end > len(fields) or any(
                    f.predictor != 1 or f.encoding != field.encoding
                    for f in fields[i:end]
                ):
                    return None
                plan.append((i, end, 1, field.decoderfun))
            i = end
        return plan

    def _parse_inter(self, plan, reader):
        ctx = self._ctx
        prev, older = ctx.past_frames[0].data, ctx.past_frames[1].data
        values = [
            prev[0] + 1 + ctx.count_skipped_frames(),
            2 * prev[1] - older[1] + _signed_vb(reader),
        ]
        for start, end, predictor, decoder in plan:
            if decoder:
                ctx.field_index = start
                group = decoder(reader, ctx)
                if start + 1 == end:
                    values.append(prev[start] + group)
                else:
                    for i, delta in enumerate(group, start):
                        values.append(prev[i] + delta)
                continue
            # Consecutive short residuals need no decoder dispatch per field.
            short = reader.take_single_byte_values(end - start)
            if short is None:
                deltas = [_signed_vb(reader) for _ in range(end - start)]
            else:
                deltas = [_SIGNED[n] for n in short]
            if predictor == 1:
                for i, delta in enumerate(deltas, start):
                    values.append(prev[i] + delta)
            else:
                for i, delta in enumerate(deltas, start):
                    values.append(int((prev[i] + older[i]) / 2) + delta)
        return Frame(FrameType.INTER, tuple(values))

    def _parse_frame(self, fdefs: list[FieldDef], reader: Reader) -> Frame:
        result: list[int | float | None] = []
        ctx = self._ctx
        ctx.field_index = 0
        field_count = ctx.field_def_counts[ctx.frame_type]
        while ctx.field_index < field_count:
            # make current frame available in context
            ctx.current_frame = result
            fdef = fdefs[ctx.field_index]
            # decode current field value
            if fdef.decoderfun is None or fdef.predictorfun is None:
                raise RuntimeError("incomplete field definition")
            predictor = fdef.predictorfun
            rawvalue = fdef.decoderfun(reader, ctx)
            # apply predictions
            if isinstance(rawvalue, tuple):
                for v in rawvalue:
                    fdef = fdefs[ctx.field_index]
                    if fdef.predictorfun is None:
                        raise RuntimeError("missing predictor")
                    result.append(fdef.predictorfun(v, ctx))
                    ctx.field_index += 1
            else:
                value = predictor(rawvalue, ctx)
                ctx.field_index += 1
                result.append(value)
        return Frame(ctx.frame_type, tuple(result))

    def _parse_event_frame(self, reader: Reader) -> bool:
        start = reader.tell() - 1
        byte = next(reader)
        try:
            event_type = EventType(byte)
        except ValueError:
            _log.warning(f"Unknown event type: {byte!r}")
            return False
        _log.debug(
            f"New event frame #{self._ctx.read_frame_count + 1:d}: {event_type.name:s}"
        )
        parser = event_map[event_type]
        event_data = parser(reader)
        if event_data is None and event_type != EventType.LOG_END:
            raise ValueError("unsupported event " + event_type.name)
        self._events.append(Event(event_type, event_data))
        self.event_ranges.append((event_type, start, reader.tell()))
        if event_type == EventType.LOG_END:
            self._end_of_log = True
        return True

    @property
    def headers(self) -> Headers:
        """Headers key-value map. This will not contain the headers describing the field definitions. To get the raw
        headers see `.Reader` instead. Key is a string, value can be a string, a number or a list of numbers.

        :type: dict
        """
        return dict(self._headers)

    @property
    def complete(self) -> bool:
        return self._end_of_log

    @property
    def invalid_frame_count(self) -> int:
        return self._ctx.invalid_frame_count

    @property
    def events(self) -> list[Event]:
        """Log events found during parsing. All the events are available only after parsing has finished.

        :type: List[Event]
        """
        return list(self._events)

    @property
    def field_names(self) -> list[str]:
        """A list of all field names found in the current header.

        :type: List[str]
        """
        return list(self._field_names)

    @property
    def reader(self) -> Reader:
        """Return the underlying `.Reader` object.

        :type: Reader
        """
        return self._reader
