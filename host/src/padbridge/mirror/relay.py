"""Relays a stream from the tablet to a ``padbridge viewer`` process on a PC display.

It serves two kinds of picture, never at once: the tablet's mirror (channel 4, §7.5) and
the second screen (scrcpy video, §7.8). For the second screen the viewer also captures the
PC's mouse and keyboard and the relay hands those events back (``on_input``).

One relay serves the active connection. It reassembles access units, drops frames of old
epochs, waits for a keyframe after every (re)start, bounds its queue, and supervises the
viewer: a crash restarts it (on the CPU decoder after a failure) and asks the tablet for a
keyframe; a lost display ends the mirror with ``failed``.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from padbridge import platform
from padbridge.mirror.viewer import EXIT_DISPLAY_GONE, encode_unit
from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.framing import Channel, Frame
from padbridge.protocol.video import AccessUnit, Reassembler

log = logging.getLogger("padbridge.mirror")

MAX_QUEUED_UNITS = 15
MAX_RESTARTS = 3
RESTART_WINDOW = 60.0
KEYFRAME_REQUEST_INTERVAL = 0.5

Send = Callable[[dict[str, Any]], Awaitable[None]]


def viewer_command(display: str, decoder: str, interactive: bool = False) -> list[str]:
    command = platform.self_command("viewer", "--monitor", display, "--decoder", decoder)
    return command + (["--input"] if interactive else [])


class MirrorChoice:
    """Remembers the last display the tablet mirrored to, so it is the next default."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> str | None:
        with contextlib.suppress(OSError, ValueError, AttributeError):
            value = json.loads(self._path.read_text()).get("display")
            return value if isinstance(value, str) else None
        return None

    def save(self, display: str) -> None:
        with contextlib.suppress(OSError):
            self._path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._path.write_text(json.dumps({"display": display}))


class MirrorRelay:
    def __init__(
        self,
        *,
        command: Callable[..., list[str]] = viewer_command,
        clock: Callable[[], float] = time.monotonic,
        channel: Channel = Channel.MIRROR,
    ) -> None:
        self._command = command
        self._clock = clock
        self._channel = channel
        self._send: Send | None = None
        self.display: str | None = None
        self.epoch: int | None = None
        self.state = "stopped"
        self.detail = ""
        self._reassembler = Reassembler(self._channel)
        self._queue: deque[AccessUnit] = deque()
        self._ready = asyncio.Event()
        self._need_key = True
        self._config = b""
        self._decoder = "auto"
        self._restarts: deque[float] = deque()
        self._last_key_request = -1e9
        self._proc: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task[None] | None = None
        self.units_shown = 0
        self.units_dropped = 0
        self.kind = "mirror"
        self.state_extra: dict[str, Any] = {}  # added to every state message (android_display)
        self._keyframe: Callable[[], Awaitable[None]] | None = None
        self._on_input: Callable[[dict[str, Any]], Awaitable[None]] | None = None

    @property
    def active(self) -> bool:
        return self._task is not None and not self._task.done()

    def describe(self) -> dict[str, Any]:
        return {
            "kind": self.kind, "state": self.state, "display": self.display, "detail": self.detail,
            "decoder": self._decoder, "units": self.units_shown, "dropped": self.units_dropped,
        }  # fmt: skip

    async def _report(self, state: str, detail: str = "") -> None:
        self.state, self.detail = state, detail
        message: dict[str, Any] = {"type": f"{self.kind}_state", "state": state}
        if self.display and self.kind != "camera":  # there it is the rotation
            message["display"] = self.display
        if detail:
            message["detail"] = detail[:256]
        message |= self.state_extra
        if self._send is not None:
            with contextlib.suppress(Exception):
                await self._send(message)

    async def start(
        self,
        send: Send,
        display: str,
        epoch: int,
        *,
        kind: str = "mirror",
        keyframe: Callable[[], Awaitable[None]] | None = None,
        on_input: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    ) -> None:
        """A new picture, a new epoch of the same one (rotation), or another display.

        ``keyframe`` asks the source for a keyframe (default: a mirror_keyframe_request to
        the tablet); ``on_input`` makes the viewer capture mouse and keyboard for it.
        """
        self._send = send
        if self.active and display == self.display and kind == self.kind:
            # Same window, new stream: drop the old epoch and wait for its keyframe.
            self.epoch = epoch
            self._config = b""
            self._queue.clear()
            self._need_key = True
            return
        await self.stop(None)
        self._send = send
        self.kind, self._keyframe, self._on_input = kind, keyframe, on_input
        self.state_extra = {}
        self.display, self.epoch = display, epoch
        self._decoder = "auto"
        self._restarts.clear()
        self._need_key = True
        self._config = b""
        self.units_shown = self.units_dropped = 0
        self._task = asyncio.create_task(self._supervise())
        await self._report("starting")
        log.info(f"{kind} started", extra={"fields": {"display": display, "epoch": epoch}})

    def set_epoch(self, epoch: int) -> None:
        """The source restarted its stream (rotation, resize): wait for its keyframe."""
        if self.active:
            self.epoch = epoch
            self._config = b""
            self._queue.clear()
            self._need_key = True

    async def stop(self, reason: str | None = "stopped") -> None:
        """End the mirror; ``reason`` None ends it silently (replaced by a new one)."""
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            log.info(f"{self.kind} stopped", extra={"fields": {"reason": reason or "replaced"}})
        self._queue.clear()
        self._reassembler = Reassembler(self._channel)
        if reason is not None and self.state != "stopped":
            await self._report("stopped", reason)
        self.state = "stopped"

    def push(self, frame: Frame) -> None:
        """A channel 4 frame from the tablet; queued for the viewer when it completes a unit."""
        try:
            unit = self._reassembler.push(frame)
        except ProtocolError:
            self._reassembler = Reassembler(self._channel)
            raise
        if unit is not None and self.kind in ("mirror", "camera"):
            self.push_unit(unit)

    def push_unit(self, unit: AccessUnit) -> None:
        """A whole access unit for the viewer (the mirror's, or the second screen's)."""
        if not self.active or unit.stream_epoch != self.epoch:
            return
        if unit.config_only:
            # Android sends SPS/PPS once per stream; every keyframe gets them, so a restarted
            # viewer can always start decoding.
            self._config = unit.data
            return
        if unit.keyframe:
            if self._config:
                unit = AccessUnit(unit.stream_epoch, unit.pts_us, self._config + unit.data, True)
            self._need_key = False
        elif self._need_key:
            self.units_dropped += 1
            self._want_keyframe()
            return
        if len(self._queue) >= MAX_QUEUED_UNITS:
            # Behind: show the next keyframe rather than catching up on stale frames.
            self.units_dropped += len(self._queue) + 1
            self._queue.clear()
            self._need_key = True
            self._want_keyframe()
            return
        self._queue.append(unit)
        self._ready.set()

    def _resume_from_keyframe(self) -> None:
        """A new viewer can only start on a keyframe: keep the queue from the first one."""
        while self._queue and not self._queue[0].keyframe:
            self._queue.popleft()
            self.units_dropped += 1
        if not self._queue:
            self._need_key = True
            self._want_keyframe()

    def _want_keyframe(self) -> None:
        now = self._clock()
        if self._send is None or now - self._last_key_request < KEYFRAME_REQUEST_INTERVAL:
            return
        self._last_key_request = now
        if self._keyframe is not None:
            task = asyncio.get_running_loop().create_task(self._keyframe())
            task.add_done_callback(lambda t: t.cancelled() or t.exception())
            return
        message: dict[str, Any] = {"type": f"{self.kind}_keyframe_request"}
        if self.epoch is not None:
            message["stream_epoch"] = self.epoch
        task = asyncio.get_running_loop().create_task(self._send(message))
        task.add_done_callback(lambda t: t.cancelled() or t.exception())

    async def _supervise(self) -> None:
        assert self.display is not None
        while True:
            try:
                proc = await asyncio.create_subprocess_exec(
                    *self._command(self.display, self._decoder, self._on_input is not None),
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL, creationflags=platform.NO_WINDOW,
                )  # fmt: skip
            except OSError as exc:
                await self._report("failed", f"viewer unavailable: {exc}")
                return
            self._proc = proc
            self._resume_from_keyframe()
            writer = asyncio.create_task(self._write(proc))
            try:
                error = await self._read(proc)
                code = await proc.wait()
            finally:
                writer.cancel()
                with contextlib.suppress(asyncio.CancelledError, ConnectionError):
                    await writer
                if proc.returncode is None:
                    proc.terminate()
                    with contextlib.suppress(ProcessLookupError):
                        await asyncio.shield(proc.wait())
                self._proc = None
            if code == EXIT_DISPLAY_GONE:
                await self._report("failed", "display disconnected")
                return
            now = self._clock()
            self._restarts.append(now)
            while self._restarts and now - self._restarts[0] > RESTART_WINDOW:
                self._restarts.popleft()
            if len(self._restarts) > MAX_RESTARTS:
                await self._report("failed", error or f"viewer exited ({code})")
                return
            if error:
                self._decoder = "cpu"  # a VA-API problem should not repeat
            fields = {"code": code, "detail": error, "decoder": self._decoder}
            log.warning(f"{self.kind} viewer exited; restarting", extra={"fields": fields})
            await self._report("starting", "restarting the viewer")

    async def _read(self, proc: asyncio.subprocess.Process) -> str:
        """Follow the viewer's events until it exits; returns its last error, if any."""
        assert proc.stdout is not None
        error = ""
        while line := (await proc.stdout.readline()).decode(errors="replace").strip():
            if line.startswith("showing"):
                await self._report("showing")
            elif line.startswith("error "):
                error = line[6:]
            elif line.startswith("monitor "):
                level = logging.INFO if line[8:] == self.display else logging.WARNING
                log.log(
                    level,
                    "viewer placed",
                    extra={"fields": {"monitor": line[8:], "wanted": self.display}},
                )
            elif line.startswith("input ") and self._on_input is not None:
                with contextlib.suppress(ValueError):
                    event = json.loads(line[6:])
                    if isinstance(event, dict):
                        await self._on_input(event)
        return error

    async def _write(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdin is not None
        while True:
            while not self._queue:
                self._ready.clear()
                await self._ready.wait()
            unit = self._queue.popleft()
            proc.stdin.write(encode_unit(unit.data))
            await proc.stdin.drain()
            self.units_shown += 1
