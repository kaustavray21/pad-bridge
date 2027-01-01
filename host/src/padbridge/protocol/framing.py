"""Frame encoding and incremental decoding (PROTOCOL.md §2)."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from enum import IntEnum

from padbridge.protocol.errors import ProtocolError

MAGIC = b"PB"
VERSION_MAJOR = 1
HEADER = struct.Struct("!2sBBB3xI")  # magic, version, channel, flags, reserved, length
HEADER_SIZE = HEADER.size  # 12

FLAG_FIRST = 0x01
FLAG_LAST = 0x02


class Channel(IntEnum):
    CONTROL = 0
    INPUT = 1
    VIDEO = 2
    AUDIO = 3  # protocol 1.1, only after audio.output is granted
    MIRROR = 4  # protocol 1.3, client -> host, only after video.mirror is granted
    CAMERA = 5  # protocol 1.10, client -> host, only after video.camera is granted


MAX_PAYLOAD = {
    Channel.CONTROL: 65_536, Channel.INPUT: 16_384, Channel.VIDEO: 65_536, Channel.AUDIO: 16_384,
    Channel.MIRROR: 65_536, Channel.CAMERA: 65_536,
}  # fmt: skip


# These carry FIRST/LAST flags (§7.1).
CHUNKED = frozenset({Channel.VIDEO, Channel.MIRROR, Channel.CAMERA})


@dataclass(frozen=True, slots=True)
class Frame:
    channel: Channel
    payload: bytes
    flags: int = 0


def encode_frame(frame: Frame) -> bytes:
    channel = Channel(frame.channel)
    if len(frame.payload) > MAX_PAYLOAD[channel]:
        raise ProtocolError("frame_too_large", f"{len(frame.payload)} bytes on {channel.name}")
    if channel not in CHUNKED and frame.flags:
        raise ValueError(f"flags must be 0 on {channel.name}")
    if not 0 <= frame.flags <= 0xFF:
        raise ValueError("flags must fit in one byte")
    return HEADER.pack(MAGIC, VERSION_MAJOR, channel, frame.flags, len(frame.payload)) + bytes(
        frame.payload
    )


class FrameDecoder:
    """Turns a byte stream into frames. Header errors are raised as soon as the
    header is complete, so an oversized length never causes buffering."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self._header: tuple[Channel, int, int] | None = None

    @property
    def buffered(self) -> int:
        return len(self._buf)

    def feed(self, data: bytes) -> list[Frame]:
        self._buf += data
        frames: list[Frame] = []
        while True:
            if self._header is None:
                if len(self._buf) < HEADER_SIZE:
                    return frames
                self._header = self._parse_header(bytes(self._buf[:HEADER_SIZE]))
                del self._buf[:HEADER_SIZE]
            channel, flags, length = self._header
            if len(self._buf) < length:
                return frames
            frames.append(Frame(channel, bytes(self._buf[:length]), flags))
            del self._buf[:length]
            self._header = None

    @staticmethod
    def _parse_header(raw: bytes) -> tuple[Channel, int, int]:
        magic, version, channel_id, flags, length = HEADER.unpack(raw)
        if magic != MAGIC:
            raise ProtocolError("malformed_frame", f"bad magic {magic!r}")
        if version != VERSION_MAJOR:
            raise ProtocolError("version_unsupported", f"frame version {version}; supported 1")
        try:
            channel = Channel(channel_id)
        except ValueError:
            raise ProtocolError("malformed_frame", f"unknown channel {channel_id}") from None
        if length > MAX_PAYLOAD[channel]:
            raise ProtocolError("frame_too_large", f"{length} bytes on {channel.name}")
        return channel, flags, length
