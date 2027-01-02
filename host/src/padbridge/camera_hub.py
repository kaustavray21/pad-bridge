"""Decides what Konkatter's cameras on this PC show, and runs ``padbridge camera``.

"Konkatter Tablet" always shows the tablet's camera. "Konkatter Camera" shows the tablet's while
the window of the app that uses it is on the tablet, and this PC's own otherwise. The tablet is
told when its camera is wanted; whether it then turns it on is the choice of its user.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from padbridge import camera, platform
from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.framing import Channel, Frame
from padbridge.protocol.video import Reassembler

log = logging.getLogger("padbridge.camera")

Send = Callable[[dict[str, Any]], Awaitable[None]]
BACKLOG = 1_000_000  # bytes the camera process may be behind before pictures are dropped
LOOK_EVERY = 1.0  # seconds, while an app uses the switching camera
RETRY = (1.0, 5.0, 30.0)
KEYFRAME_EVERY = 0.5


def users(
    device: str,
    proc: Path = Path("/proc"),
    objects: Callable[[], list[dict[str, Any]]] = camera.pipewire_objects,
) -> list[int]:
    """The programs that have the device open, and their parents: a browser's window belongs to
    a parent of the process that reads the camera. Only this user's are visible."""
    found: list[int] = []

    def add(pid: int) -> None:
        while pid > 1 and pid not in found:
            found.append(pid)
            try:
                pid = int((proc / str(pid) / "stat").read_text().rpartition(")")[2].split()[1])
            except (OSError, ValueError, IndexError):
                break

    for entry in proc.iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            if not any(os.readlink(fd) == device for fd in (entry / "fd").iterdir()):
                continue
        except OSError:
            continue
        with contextlib.suppress(OSError):
            if (entry / "comm").read_text().strip() == "pipewire":  # reads it for other programs
                for pid in camera.pipewire_users(objects(), device):
                    add(pid)
                continue
        add(int(entry.name))
    return found


def window_is_on(connector: str, pids: list[int]) -> bool | None:  # pragma: no cover - needs GNOME
    """Asks Konkatter's GNOME extension; None when it is not there or sees no such window."""
    from gi.repository import Gio, GLib

    with contextlib.suppress(GLib.Error):
        answer = Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
            "local.padbridge.Windows", "/local/padbridge/Windows", "local.padbridge.Windows",
            "IsOn", GLib.Variant("(sau)", (connector, pids)), None,
            Gio.DBusCallFlags.NO_AUTO_START, 500,
        )  # fmt: skip
        return {"yes": True, "no": False}.get(answer.unpack()[0])
    return None


def app_is_on(connector: str) -> bool | None:
    """Whether the app that uses "Konkatter Camera" is on that monitor. None without an answer."""
    device = camera.devices().get("auto")
    return window_is_on(connector, users(device)) if device is not None else None


class CameraHub:
    def __init__(
        self,
        *,
        command: Callable[[], list[str]] = lambda: platform.self_command("camera"),
        ready: Callable[[], bool] = lambda: bool(camera.devices()),
        on_tablet: Callable[[], bool | None] = lambda: None,
    ) -> None:
        self._command, self._ready, self._on_tablet = command, ready, on_tablet
        self._task: asyncio.Task[None] | None = None
        self._proc: asyncio.subprocess.Process | None = None
        self._send: Send | None = None
        self._epoch: int | None = None  # of the tablet's camera, while it is on
        self._rotation = 0
        self._config = b""
        self._need_key = True
        self._asked = 0.0
        self._reassembler = Reassembler(Channel.CAMERA)
        self._told: bool | None = None
        self.used = {"auto": False, "tablet": False}
        self.auto = "none"
        self.units = 0

    @property
    def active(self) -> bool:
        return self._epoch is not None

    def describe(self) -> dict[str, Any]:
        return {
            "tablet_on": self.active,
            "used": dict(self.used),
            "auto": self.auto,
            "units": self.units,
        }

    # the camera process

    def open(self) -> None:
        self._task = asyncio.create_task(self._supervise())

    async def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def _supervise(self) -> None:
        failures = 0
        while True:
            if await asyncio.to_thread(self._ready):
                began = time.monotonic()
                with contextlib.suppress(OSError):
                    await self._run()
                failures = 0 if time.monotonic() - began > 60 else failures + 1
                self.used = dict.fromkeys(self.used, False)
                await self._tell()
            await asyncio.sleep(RETRY[min(failures, len(RETRY) - 1)] if failures else RETRY[1])

    async def _run(self) -> None:
        proc = await asyncio.create_subprocess_exec(
            *self._command(), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, creationflags=platform.NO_WINDOW,
        )  # fmt: skip
        self._proc, self._need_key = proc, True
        self._control({"auto": self.auto})
        self._control({"rotate": self._rotation})
        looking = asyncio.create_task(self._look())
        try:
            assert proc.stdout is not None
            while line := (await proc.stdout.readline()).decode(errors="replace").strip():
                word, _, rest = line.partition(" ")
                if word == "use":
                    kind, _, number = rest.partition(" ")
                    self.used[kind] = number == "1"
                    log.info("camera in use", extra={"fields": dict(self.used)})
                    self._need_key = True
                    await self.decide()
                elif word == "showing" and self.active:
                    await self._report("showing")
                elif word in ("error", "busy"):
                    log.warning("camera problem", extra={"fields": {"detail": rest[:200]}})
        finally:
            looking.cancel()
            self._proc = None
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    proc.terminate()
                await asyncio.shield(proc.wait())

    def _control(self, message: dict[str, object]) -> None:
        if self._proc is not None and self._proc.stdin is not None:
            self._proc.stdin.write(camera.encode_control(message))

    async def _look(self) -> None:
        while True:
            await asyncio.sleep(LOOK_EVERY)
            if self.used["auto"]:
                await self.decide()

    async def decide(self) -> None:
        """Without a tablet, or without an answer about the window, the PC's own camera."""
        auto = "none"
        if self.used["auto"]:
            there = self._send is not None and await asyncio.to_thread(self._on_tablet)
            auto = "tablet" if there else "pc"
        if auto != self.auto:
            self.auto = auto
            self._control({"auto": auto})
            self._need_key = True
        await self._tell()

    # the tablet

    @property
    def _wanted(self) -> bool:
        return self.used["tablet"] or (self.used["auto"] and self.auto == "tablet")

    async def _tell(self) -> None:
        if self._send is not None and self._wanted != self._told:
            self._told = self._wanted
            with contextlib.suppress(Exception):
                await self._send({"type": "camera_wanted", "wanted": self._wanted})

    async def attach(self, send: Send) -> None:
        self._send, self._told = send, None
        await self.decide()

    async def detach(self) -> None:
        self._send = None
        self._epoch = None
        await self.decide()

    async def _report(self, state: str, detail: str = "") -> None:
        if self._send is not None:
            with contextlib.suppress(Exception):
                message: dict[str, Any] = {"type": "camera_state", "state": state}
                if self._epoch is not None:
                    message["stream_epoch"] = self._epoch
                await self._send(message | ({"detail": detail[:256]} if detail else {}))

    async def start(self, epoch: int, rotation: int) -> None:
        self._epoch, self._rotation = epoch, rotation
        self._config, self._need_key = b"", True
        self._control({"rotate": rotation})
        await self._report("showing" if self._proc is not None else "starting")

    async def stop(self, reason: str, epoch: int | None = None) -> None:
        if epoch is not None and epoch != self._epoch:
            return  # of a camera before this one
        await self._report("stopped", reason)
        self._epoch = None

    def push(self, frame: Frame) -> None:
        """A channel 5 frame. Pictures that nobody looks at are not decoded."""
        try:
            unit = self._reassembler.push(frame)
        except ProtocolError:
            self._reassembler = Reassembler(Channel.CAMERA)
            raise
        if unit is None or unit.stream_epoch != self._epoch:
            return
        if unit.config_only:
            self._config = unit.data
            return
        pipe = self._proc.stdin if self._proc is not None else None
        if pipe is None or not self._wanted:
            self._need_key = True
            return
        if pipe.transport.get_write_buffer_size() > BACKLOG:
            self._need_key = True
        if self._need_key and not unit.keyframe:
            self._ask_keyframe()
            return
        self._need_key = False
        data = self._config + unit.data if unit.keyframe else unit.data
        pipe.write(camera.HEADER.pack(len(data)) + data)
        self.units += 1

    def _ask_keyframe(self) -> None:
        now = time.monotonic()
        if self._send is None or now - self._asked < KEYFRAME_EVERY:
            return
        self._asked = now
        message = {"type": "camera_keyframe_request", "stream_epoch": self._epoch}
        task = asyncio.get_running_loop().create_task(self._send(message))
        task.add_done_callback(lambda t: t.cancelled() or t.exception())
