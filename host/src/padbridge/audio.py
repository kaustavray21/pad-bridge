"""Tablet speakers: a "Pad Go speakers" output device on the host (PROTOCOL.md §7.3).

``pw-record`` with media.class=Audio/Sink *is* the output device: apps and GNOME's sound
settings see a normal speaker, and its volume slider scales the PCM it records. It runs as
a separate process so a PipeWire problem cannot stall the host (in-process GStreamer
PipeWire audio hung during testing, exp-004).

The device exists while a tablet that can play audio is connected, and for a short grace
period after, so a quick replug does not switch the sound to the laptop speakers. PipeWire
remembers the user's choice of output by node name, so choosing it once is enough.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import shutil
from collections import deque
from collections.abc import Callable

from padbridge import platform

log = logging.getLogger("padbridge.audio")

RATE = 48_000
CHANNELS = 2
BYTES_PER_FRAME = 4  # S16LE stereo
BYTES_PER_MS = RATE * BYTES_PER_FRAME // 1000  # 192
CHUNK_BYTES = 4096  # about 21 ms; within the audio channel's 16 KiB frame limit
SILENCE_GRACE_BYTES = 500 * BYTES_PER_MS  # keep sending silence this long, then stop
MAX_BACKLOG_BYTES = 200 * BYTES_PER_MS  # older audio is dropped, never delayed
RESTART_DELAY = 2.0
NODE_NAME = "padbridge_speakers"
DESCRIPTION = "Pad Go speakers"


def record_command(binary: str = "pw-record") -> list[str]:
    props = {
        "media.class": "Audio/Sink",
        "node.name": NODE_NAME,
        "node.description": DESCRIPTION,
        "priority.session": 100,  # never chosen as the default by itself
        "node.want-driver": True,  # play even when no hardware device drives the graph
        "node.always-process": True,
    }
    return [
        binary, "--raw", "--rate", str(RATE), "--channels", str(CHANNELS), "--format", "s16",
        "--latency", "10ms", "-P", json.dumps(props), "-",
    ]  # fmt: skip


class SilenceGate:
    """Drops sustained digital silence, so an idle output costs no USB bandwidth.

    The first SILENCE_GRACE_BYTES of silence still pass, so gaps between sounds and the
    tail of a sound play normally.
    """

    def __init__(self) -> None:
        self._silent = 0

    def passes(self, chunk: bytes) -> bool:
        if chunk.count(0) != len(chunk):
            self._silent = 0
            return True
        self._silent += len(chunk)
        return self._silent <= SILENCE_GRACE_BYTES


class Chunker:
    """Re-slices a byte stream into whole-sample chunks of at most CHUNK_BYTES."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, data: bytes) -> list[bytes]:
        self._buf += data
        whole = len(self._buf) - len(self._buf) % BYTES_PER_FRAME
        chunks = [
            bytes(self._buf[i : min(i + CHUNK_BYTES, whole)]) for i in range(0, whole, CHUNK_BYTES)
        ]
        del self._buf[:whole]
        return chunks


class AudioBacklog:
    """Chunks waiting to go to the tablet; the oldest are dropped beyond MAX_BACKLOG_BYTES."""

    def __init__(self) -> None:
        self._chunks: deque[bytes] = deque()
        self._bytes = 0
        self.dropped = 0
        self.ready = asyncio.Event()

    def push(self, chunk: bytes) -> None:
        self._chunks.append(chunk)
        self._bytes += len(chunk)
        while self._bytes > MAX_BACKLOG_BYTES:
            self._bytes -= len(self._chunks.popleft())
            self.dropped += 1
        self.ready.set()

    def clear(self) -> None:
        self._chunks.clear()
        self._bytes = 0

    async def next(self) -> bytes:
        while not self._chunks:
            self.ready.clear()
            await self.ready.wait()
        chunk = self._chunks.popleft()
        self._bytes -= len(chunk)
        return chunk


class AudioOutput:
    """Runs pw-record while wanted and hands PCM chunks to ``on_chunk`` on the event loop."""

    def __init__(
        self,
        on_chunk: Callable[[bytes], None],
        *,
        command: list[str] | None = None,
        restart_delay: float = RESTART_DELAY,
    ) -> None:
        self._on_chunk = on_chunk
        self._command = command
        self._restart_delay = restart_delay
        self._task: asyncio.Task[None] | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        if self.running:
            return
        command = self._command or record_command(shutil.which("pw-record") or "pw-record")
        self._task = asyncio.create_task(self._supervise(command))

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _supervise(self, command: list[str]) -> None:
        while True:
            try:
                proc = await asyncio.create_subprocess_exec(
                    *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                    creationflags=platform.NO_WINDOW,
                )  # fmt: skip
            except OSError as exc:
                log.warning("tablet speakers unavailable", extra={"fields": {"detail": str(exc)}})
                return
            log.info("tablet speakers ready", extra={"fields": {"device": DESCRIPTION}})
            try:
                await self._pump(proc)
            finally:
                if proc.returncode is None:
                    proc.terminate()
                    with contextlib.suppress(ProcessLookupError):
                        await asyncio.shield(proc.wait())
            log.warning("tablet speakers stopped; restarting",
                        extra={"fields": {"code": proc.returncode}})  # fmt: skip
            await asyncio.sleep(self._restart_delay)

    async def _pump(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdout is not None
        chunker, gate = Chunker(), SilenceGate()
        while data := await proc.stdout.read(CHUNK_BYTES):
            for chunk in chunker.feed(data):
                if gate.passes(chunk):
                    self._on_chunk(chunk)
        await proc.wait()
