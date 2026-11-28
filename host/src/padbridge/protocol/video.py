"""Video channel chunking and reassembly (PROTOCOL.md §7)."""

from __future__ import annotations

import struct
from dataclasses import dataclass

from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.framing import CHUNKED, FLAG_FIRST, FLAG_LAST, MAX_PAYLOAD, Channel, Frame

SUBHEADER = struct.Struct("!IQB3xI")  # stream_epoch, pts_us, frame_flags, reserved, au_size
SUBHEADER_SIZE = SUBHEADER.size  # 20
FRAME_KEY = 0x01
FRAME_CONFIG = 0x02
MAX_CHUNK = MAX_PAYLOAD[Channel.VIDEO]
MAX_AU_SIZE = 8 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class AccessUnit:
    stream_epoch: int
    pts_us: int
    data: bytes
    keyframe: bool = False
    config_only: bool = False

    @property
    def frame_flags(self) -> int:
        return (FRAME_KEY if self.keyframe else 0) | (FRAME_CONFIG if self.config_only else 0)


def chunk_access_unit(
    au: AccessUnit, max_chunk: int = MAX_CHUNK, channel: Channel = Channel.VIDEO
) -> list[Frame]:
    """Split one access unit into video (or mirror, §7.5) frames of at most ``max_chunk``
    payload bytes."""
    if not au.data:
        raise ValueError("empty access unit")
    if len(au.data) > MAX_AU_SIZE:
        raise ValueError(f"access unit of {len(au.data)} bytes exceeds {MAX_AU_SIZE}")
    head = SUBHEADER.pack(au.stream_epoch, au.pts_us, au.frame_flags, len(au.data))
    first_room = max_chunk - SUBHEADER_SIZE
    pieces = [head + au.data[:first_room]]
    pieces += [au.data[i : i + max_chunk] for i in range(first_room, len(au.data), max_chunk)]
    frames = []
    for index, payload in enumerate(pieces):
        flags = (FLAG_FIRST if index == 0 else 0) | (FLAG_LAST if index == len(pieces) - 1 else 0)
        frames.append(Frame(channel, payload, flags))
    return frames


class Reassembler:
    """Rebuild access units from video or mirror frames, discarding broken ones (§7.1)."""

    def __init__(self, channel: Channel = Channel.VIDEO) -> None:
        assert channel in CHUNKED
        self._channel = channel
        self._head: tuple[int, int, int, int] | None = None
        self._parts: list[bytes] = []
        self._size = 0
        self.discarded = 0

    def push(self, frame: Frame) -> AccessUnit | None:
        if frame.channel is not self._channel:
            raise ValueError(f"not a {self._channel.name.lower()} frame")
        payload = frame.payload
        if frame.flags & FLAG_FIRST:
            if self._head is not None:
                self.discarded += 1  # previous unit never got LAST
            if len(payload) < SUBHEADER_SIZE:
                raise ProtocolError("malformed_frame", "video chunk shorter than sub-header")
            epoch, pts, flags, size = SUBHEADER.unpack(payload[:SUBHEADER_SIZE])
            if size == 0 or size > MAX_AU_SIZE:
                raise ProtocolError("malformed_frame", f"bad au_size {size}")
            self._head, self._parts = (epoch, pts, flags, size), []
            self._size = 0
            payload = payload[SUBHEADER_SIZE:]
        elif self._head is None:
            self.discarded += 1  # continuation without a start
            return None
        self._parts.append(payload)
        self._size += len(payload)
        epoch, pts, flags, size = self._head
        if self._size > size:
            self.discarded += 1
            self._head = None
            return None
        if not frame.flags & FLAG_LAST:
            return None
        self._head = None
        if self._size != size:
            self.discarded += 1
            return None
        return AccessUnit(
            epoch, pts, b"".join(self._parts), bool(flags & FRAME_KEY), bool(flags & FRAME_CONFIG)
        )
