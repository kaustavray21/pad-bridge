"""A client for scrcpy's server (v5.0.1) running on the tablet as the adb shell user.

See exp-006 and scrcpy's doc/develop.md. One session is one server process and up to
three sockets over an ``adb forward`` (video, audio, control, in that order). The server
deletes its jar when it starts, so each session pushes its own copy. The session's random
``scid`` names the abstract socket; nothing else on the PC listens for it.

Video packets become :class:`AccessUnit` values (a new epoch for each capture session, for
example after a resize). Audio arrives as raw 48 kHz stereo S16LE PCM. Control messages
are built by the ``encode_*`` functions below.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import secrets
import socket
import struct
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from padbridge import platform
from padbridge.protocol.video import AccessUnit
from padbridge.second_screen.server_jar import VERSION
from padbridge.transport.adb import Adb

log = logging.getLogger("padbridge.second_screen")

CODEC_H264 = 0x68323634
CODEC_RAW = 0x00726177
FLAG_SESSION = 1 << 63
FLAG_CONFIG = 1 << 62
FLAG_KEY = 1 << 61
PTS_MASK = FLAG_KEY - 1
MAX_PACKET = 8 * 1024 * 1024
DEVICE_NAME_SIZE = 64
CONNECT_TIMEOUT = 8.0
_NEW_DISPLAY = re.compile(r"New display: (\d+)x(\d+)/(\d+) \(id=(\d+)\)")

# Control message types and Android constants used by them.
TYPE_INJECT_KEYCODE = 0
TYPE_INJECT_TEXT = 1
TYPE_INJECT_TOUCH = 2
TYPE_INJECT_SCROLL = 3
TYPE_START_APP = 16
TYPE_RESET_VIDEO = 17
POINTER_ID_MOUSE = -1
TEXT_MAX_BYTES = 300


@dataclass(frozen=True)
class Options:
    video: bool = True
    audio: bool = False
    control: bool = False
    new_display: str | None = None  # "1920x1080/240"
    max_fps: int = 30
    video_bit_rate: int = 8_000_000
    audio_source: str = "output"  # REMOTE_SUBMIX: all tablet sound, the tablet goes quiet
    ime_policy: str | None = None  # "hide": no on-screen keyboard on the new display

    def args(self, scid: int) -> list[str]:
        args = [
            f"scid={scid:08x}", "log_level=info", "tunnel_forward=true",
            f"video={str(self.video).lower()}", f"audio={str(self.audio).lower()}",
            f"control={str(self.control).lower()}", "cleanup=true",
        ]  # fmt: skip
        if self.video:
            args += [f"max_fps={self.max_fps}", f"video_bit_rate={self.video_bit_rate}"]
            if self.new_display:
                args.append(f"new_display={self.new_display}")
                if self.ime_policy:
                    args.append(f"display_ime_policy={self.ime_policy}")
        if self.audio:
            args += ["audio_codec=raw", f"audio_source={self.audio_source}"]
        return args


def encode_touch(
    action: int, x: int, y: int, width: int, height: int, *,
    pressure: float = 1.0, buttons: int = 0, action_button: int = 0,
) -> bytes:  # fmt: skip
    """A mouse event (POINTER_ID_MOUSE) at (x, y) on a frame of width x height."""
    fixed = 0xFFFF if pressure >= 1 else max(0, int(pressure * 0x10000))
    return struct.pack(
        ">BBqiiHHHii", TYPE_INJECT_TOUCH, action, POINTER_ID_MOUSE, x, y, width, height,
        fixed, action_button, buttons,
    )  # fmt: skip


def _i16(value: float) -> int:
    """scrcpy's signed fixed point for scroll amounts, whose range is [-16, 16]."""
    unit = max(-1.0, min(1.0, value / 16))
    return 0x7FFF if unit >= 1 else int(unit * 0x8000)


def encode_scroll(x: int, y: int, width: int, height: int, hscroll: float, vscroll: float) -> bytes:
    return struct.pack(
        ">BiiHHhhi", TYPE_INJECT_SCROLL, x, y, width, height, _i16(hscroll), _i16(vscroll), 0
    )


def encode_keycode(action: int, keycode: int, meta: int = 0, repeat: int = 0) -> bytes:
    return struct.pack(">BBiii", TYPE_INJECT_KEYCODE, action, keycode, repeat, meta)


def encode_text(text: str) -> bytes:
    data = text.encode()[:TEXT_MAX_BYTES]
    data = data.decode(errors="ignore").encode()  # never cut a character in half
    return struct.pack(">BI", TYPE_INJECT_TEXT, len(data)) + data


def encode_start_app(package: str) -> bytes:
    data = package.encode()[:255]
    return struct.pack(">BB", TYPE_START_APP, len(data)) + data


def encode_reset_video() -> bytes:
    return struct.pack(">B", TYPE_RESET_VIDEO)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class SessionEnded(ConnectionError):
    pass


class ScrcpySession:
    """One scrcpy server on the tablet. Callbacks run on the event loop."""

    def __init__(
        self,
        adb: Adb,
        jar: Path,
        options: Options,
        *,
        on_unit: Callable[[AccessUnit], None] = lambda unit: None,
        on_size: Callable[[int, int], None] = lambda w, h: None,
        on_pcm: Callable[[bytes], None] = lambda pcm: None,
        on_end: Callable[[str], None] = lambda reason: None,
        connect_timeout: float = CONNECT_TIMEOUT,
    ) -> None:
        self._adb = adb
        self._jar = jar
        self.options = options
        self._on_unit, self._on_size, self._on_pcm, self._on_end = on_unit, on_size, on_pcm, on_end
        self._connect_timeout = connect_timeout
        self._scid = secrets.randbits(31)
        self._port = 0
        self._proc: asyncio.subprocess.Process | None = None
        self._streams: list[tuple[asyncio.StreamReader, asyncio.StreamWriter]] = []
        self._control: asyncio.StreamWriter | None = None
        self._tasks: list[asyncio.Task[None]] = []
        self._stopping = False
        self.display_id: int | None = None
        self.size: tuple[int, int] | None = None
        self.device_name = ""
        self.epoch = 0

    @property
    def remote_jar(self) -> str:
        return f"/data/local/tmp/padbridge-display-{self._scid:08x}.jar"

    async def start(self) -> None:
        """Push, forward, launch, and connect; raises on failure (and cleans up)."""
        try:
            await asyncio.to_thread(self._adb.push, str(self._jar), self.remote_jar)
            self._port = _free_port()
            await asyncio.to_thread(
                self._adb.forward, self._port, f"localabstract:scrcpy_{self._scid:08x}"
            )
            argv = self._adb.command(
                "shell", f"CLASSPATH={self.remote_jar}", "app_process", "/",
                "com.genymobile.scrcpy.Server", VERSION, *self.options.args(self._scid),
            )  # fmt: skip
            self._proc = await asyncio.create_subprocess_exec(
                *argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                creationflags=platform.NO_WINDOW,
            )  # fmt: skip
            self._tasks.append(asyncio.create_task(self._follow_log()))
            await asyncio.wait_for(self._connect(), self._connect_timeout)
        except BaseException:
            await self.stop()
            raise

    async def _connect(self) -> None:
        kinds = [k for k, on in (("video", self.options.video), ("audio", self.options.audio),
                                 ("control", self.options.control)) if on]  # fmt: skip
        first = await self._open_first()
        streams = [first] + [
            await asyncio.open_connection("127.0.0.1", self._port) for _ in kinds[1:]
        ]
        self._streams = streams
        name = await first[0].readexactly(DEVICE_NAME_SIZE)
        self.device_name = name.rstrip(b"\0").decode(errors="replace")
        for kind, (reader, writer) in zip(kinds, streams, strict=True):
            if kind == "video":
                if int.from_bytes(await reader.readexactly(4), "big") != CODEC_H264:
                    raise SessionEnded("the tablet did not send H.264")
                self._tasks.append(asyncio.create_task(self._read(self._video, reader)))
            elif kind == "audio":
                if int.from_bytes(await reader.readexactly(4), "big") != CODEC_RAW:
                    raise SessionEnded("the tablet cannot capture its sound")
                self._tasks.append(asyncio.create_task(self._read(self._audio, reader)))
            else:
                self._control = writer
                self._tasks.append(asyncio.create_task(self._read(self._drain_device, reader)))

    async def _open_first(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """adb accepts the connection before the server listens: wait for its dummy byte."""
        while True:
            try:
                reader, writer = await asyncio.open_connection("127.0.0.1", self._port)
            except ConnectionRefusedError:
                await asyncio.sleep(0.1)
                continue
            try:
                await reader.readexactly(1)
                return reader, writer
            except asyncio.IncompleteReadError:
                writer.close()
                await asyncio.sleep(0.1)

    async def _follow_log(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        while line := (await self._proc.stdout.readline()).decode(errors="replace").strip():
            if match := _NEW_DISPLAY.search(line):
                self.display_id = int(match.group(4))
            level = logging.WARNING if ("ERROR" in line or "Exception" in line) else logging.DEBUG
            log.log(level, "tablet display server", extra={"fields": {"line": line[:300]}})

    async def _read(self, handler: Callable[[asyncio.StreamReader], object], reader) -> None:
        try:
            while True:
                await handler(reader)  # type: ignore[misc]
        except (asyncio.IncompleteReadError, ConnectionError, SessionEnded) as exc:
            if not self._stopping:
                self._stopping = True
                reason = str(exc) if isinstance(exc, SessionEnded) else "the tablet ended it"
                self._on_end(reason)

    async def _video(self, reader: asyncio.StreamReader) -> None:
        head = await reader.readexactly(12)
        value, size = struct.unpack(">QI", head)
        if value & FLAG_SESSION:
            width, height = struct.unpack(">II", head[4:])
            self.size = (width, height)
            self.epoch += 1
            self._on_size(width, height)
            return
        if size > MAX_PACKET:
            raise SessionEnded(f"video packet of {size} bytes")
        data = await reader.readexactly(size)
        self._on_unit(AccessUnit(
            self.epoch, value & PTS_MASK, data,
            keyframe=bool(value & FLAG_KEY), config_only=bool(value & FLAG_CONFIG),
        ))  # fmt: skip

    async def _audio(self, reader: asyncio.StreamReader) -> None:
        _value, size = struct.unpack(">QI", await reader.readexactly(12))
        if size > MAX_PACKET:
            raise SessionEnded(f"audio packet of {size} bytes")
        self._on_pcm(await reader.readexactly(size))

    async def _drain_device(self, reader: asyncio.StreamReader) -> None:
        # Device messages (clipboard, acks) are not used; read them so the socket never fills.
        if not await reader.read(4096):
            raise asyncio.IncompleteReadError(b"", None)

    async def send(self, message: bytes) -> None:
        if self._control is None or self._stopping:
            return
        with contextlib.suppress(ConnectionError):
            self._control.write(message)
            await self._control.drain()

    async def stop(self) -> None:
        self._stopping = True
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._tasks.clear()
        for _reader, writer in self._streams:
            writer.close()
        self._streams.clear()
        self._control = None
        if self._proc is not None and self._proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                self._proc.terminate()
            with contextlib.suppress(TimeoutError, ProcessLookupError):
                await asyncio.wait_for(self._proc.wait(), 3)
        if self._port:
            await asyncio.to_thread(self._adb.remove_forward, self._port)
            self._port = 0
