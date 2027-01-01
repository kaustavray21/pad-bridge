"""The second screen and tablet sound, run from the host (§7.8, §7.9).

``SecondScreen`` starts a scrcpy session that creates a new Android display on the tablet,
shows it through the relay's viewer on a PC display, and sends the viewer's mouse and
keyboard back. ``TabletSound`` runs a separate audio-only session, so moving the tablet's
sound between the tablet and a PC output never closes the second screen's apps.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import shutil
from collections import deque
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from padbridge import platform
from padbridge.display.outputs import Output
from padbridge.mirror.relay import MirrorRelay
from padbridge.second_screen import scrcpy
from padbridge.second_screen.input import InputMapper
from padbridge.second_screen.scrcpy import Options, ScrcpySession
from padbridge.transport.adb import Adb, AdbError

log = logging.getLogger("padbridge.second_screen")

Send = Callable[[dict[str, Any]], Awaitable[None]]
QUALITIES = {  # long edge cap, fps, bit rate
    "balanced": (1920, 30, 8_000_000),
    "smooth": (1920, 60, 12_000_000),
    "sharp": (3840, 30, 16_000_000),
}
# Density for a 1920-wide display: compact lays Android out like a desktop monitor (best
# with a mouse); large like a tablet. 240 made OxygenOS's drawer icons far too big.
SIZES = {"compact": 160, "comfortable": 200, "large": 240}
KEYCODE_BACK, KEYCODE_FORWARD = 4, 125
TV_LAUNCHER = "local.padbridge.client.tv.TvLauncherActivity"
NOT_READY = "run `make display-server` on the PC first"
MAX_SOUND_BACKLOG = 200 * 192  # 200 ms of 48 kHz stereo S16LE; older sound is dropped


def display_spec(output: Output, quality: str, size: str = "compact") -> tuple[str, int, int]:
    """scrcpy's new_display value (WxH/dpi), fps, and bit rate for a PC display."""
    cap, fps, bitrate = QUALITIES.get(quality, QUALITIES["balanced"])
    scale = min(1.0, cap / max(output.width, output.height, 1))
    width = max(320, round(output.width * scale) // 2 * 2)
    height = max(240, round(output.height * scale) // 2 * 2)
    dpi = max(120, min(640, round(SIZES.get(size, 160) * max(width, height) / 1920)))
    return f"{width}x{height}/{dpi}", fps, bitrate


SessionFactory = Callable[..., ScrcpySession]
# The adb connection to the device of the current session; AdbError says why there is none.
OpenAdb = Callable[[], Awaitable[Adb]]


class SecondScreen:
    def __init__(
        self,
        relay: MirrorRelay,
        adb: OpenAdb,
        jar: Callable[[], Path | None],
        *,
        session_factory: SessionFactory = ScrcpySession,
        launcher_package: Callable[[], str | None] = lambda: None,
    ) -> None:
        self._relay = relay
        self._launcher_package = launcher_package
        self._adb_now: Adb | None = None
        self._adb = adb
        self._jar = jar
        self._factory = session_factory
        self._session: ScrcpySession | None = None
        self._watch: asyncio.Task[None] | None = None
        self._send: Send | None = None
        self._mapper = InputMapper(1, 1)
        self.display: str | None = None
        self._shown: tuple[Any, ...] | None = None

    @property
    def active(self) -> bool:
        return self._session is not None

    def serves(self, send: Send) -> bool:
        """Whether the connection with this ``send`` started the second screen."""
        return self._session is not None and self._send == send

    async def _state(self, send: Send, state: str, display: str, detail: str = "") -> None:
        message: dict[str, Any] = {
            "type": "second_screen_state",
            "state": state,
            "display": display,
        }
        if detail:
            message["detail"] = detail[:256]
        message |= self._relay.state_extra
        with contextlib.suppress(Exception):
            await send(message)

    async def start(self, send: Send, output: Output, quality: str, size: str = "compact") -> None:
        wanted = (output.id, *display_spec(output, quality, size))
        if self.serves(send) and self._relay.active and wanted == self._shown:
            await self._state(send, self._relay.state, output.id)  # tapped again meanwhile
            return
        await self.stop(None)
        jar = self._jar()
        if jar is None:
            await self._state(send, "failed", output.id, NOT_READY)
            return
        try:
            adb = await self._adb()
        except AdbError as exc:
            await self._state(send, "failed", output.id, str(exc))
            return
        spec, fps, bitrate = display_spec(output, quality, size)
        self._adb_now = adb
        # Typing on the second screen comes from the PC's keyboard: Android's on-screen
        # keyboard would only cover the apps there.
        options = Options(
            control=True, new_display=spec, max_fps=fps, video_bit_rate=bitrate, ime_policy="hide"
        )
        session = self._factory(
            adb, jar, options,
            on_unit=self._relay.push_unit, on_size=self._on_size,
            on_end=lambda reason: asyncio.get_running_loop().create_task(self._ended(reason)),
        )  # fmt: skip
        self._send, self.display, self._shown = send, output.id, wanted
        self._session = session
        # The first capture session is epoch 1; the relay is ready before its first unit.
        await self._relay.start(
            send, output.id, 1, kind="second_screen", keyframe=self._keyframe, on_input=self._input
        )
        try:
            await session.start()
        except Exception as exc:
            if self._session is not session:
                return  # stopped or replaced while it started
            log.warning("second screen failed to start", extra={"fields": {"detail": str(exc)}})
            self._session = None
            await self._relay.stop(None)
            await self._state(send, "failed", output.id, f"could not start on the tablet: {exc}")
            return
        if self._session is not session:
            await session.stop()
            return
        self._watch = asyncio.create_task(self._watch_relay(session))
        log.info("second screen started", extra={"fields": {"display": output.id, "spec": spec}})
        self._announce = asyncio.create_task(self._announce_display(session))

    async def _announce_display(self, session: ScrcpySession) -> None:
        """Once Android names the display: tell the tablet, and open PadBridge's launcher there."""
        for _ in range(60):
            if session.display_id is not None or self._session is not session:
                break
            await asyncio.sleep(0.05)
        if session.display_id is None or self._session is not session:
            return
        self._relay.state_extra = {"android_display": session.display_id}
        if self._send is not None and self.display is not None:
            state = self._relay.state if self._relay.state != "stopped" else "starting"
            await self._state(self._send, state, self.display)
        await self.open_launcher()

    async def open_launcher(self, show: str | None = None) -> bool:
        session, package, adb = self._session, self._launcher_package(), self._adb_now
        if session is None or session.display_id is None or package is None or adb is None:
            return False
        extras = [("show", show)] if show else []
        try:
            await asyncio.to_thread(
                adb.start_activity, f"{package}/{TV_LAUNCHER}", session.display_id, extras
            )
        except Exception as exc:  # the stock launcher stays usable
            log.warning("could not open the TV launcher", extra={"fields": {"detail": str(exc)}})
            return False
        return True

    async def key(self, key: str) -> None:
        """back, forward (key codes on the second display), home and recents (our launcher)."""
        session = self._session
        if session is None:
            return
        if key in ("back", "forward"):
            code = KEYCODE_BACK if key == "back" else KEYCODE_FORWARD
            await session.send(scrcpy.encode_keycode(0, code))
            await session.send(scrcpy.encode_keycode(1, code))
        elif key in ("home", "recents"):
            await self.open_launcher("recents" if key == "recents" else None)

    def _on_size(self, width: int, height: int) -> None:
        self._mapper.resize(width, height)
        if self._session is not None and self._session.epoch > 1:
            self._relay.set_epoch(self._session.epoch)  # a resize starts a new stream

    async def _keyframe(self) -> None:
        if self._session is not None:
            await self._session.send(scrcpy.encode_reset_video())

    async def _input(self, event: dict[str, Any]) -> None:
        session = self._session
        if session is None:
            return
        if event.get("t") == "nav" and event.get("a") in ("back", "home", "recents", "forward"):
            await self.key(str(event["a"]))
            return
        for message in self._mapper.handle(event):
            await session.send(message)

    async def open_app(self, package: str) -> bool:
        if self._session is None:
            return False
        await self._session.send(scrcpy.encode_start_app(package))
        return True

    async def _watch_relay(self, session: ScrcpySession) -> None:
        """The viewer can end on its own (display unplugged): then close the tablet side."""
        while self._session is session:
            await asyncio.sleep(0.5)
            if not self._relay.active:
                await self._close_session()
                return

    async def _ended(self, reason: str) -> None:
        if self._session is None:
            return
        log.info("second screen ended by the tablet", extra={"fields": {"reason": reason}})
        await self._close_session()
        await self._relay.stop(reason)

    async def _close_session(self) -> None:
        session, self._session = self._session, None
        if session is not None:
            await session.stop()

    async def stop(self, reason: str | None = "stopped") -> None:
        watch, self._watch = self._watch, None
        if watch is not None and watch is not asyncio.current_task():
            watch.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watch
        if self._session is None:
            return
        await self._close_session()
        if self._relay.kind == "second_screen":
            await self._relay.stop(reason)


def pw_play_command(target: str | None = None) -> list[str]:
    """Without a target the stream follows the PC's default output, so the tablet's sound
    moves with GNOME's sound menu."""
    command = [
        shutil.which("pw-play") or "pw-play", "--raw", "--rate", "48000", "--channels", "2",
        "--format", "s16", "--latency", "40ms",
    ]  # fmt: skip
    return command + (["--target", target] if target else []) + ["-"]


class TabletSound:
    """Where the tablet's own sound plays: on the tablet, or on a PC output (§7.9)."""

    def __init__(
        self,
        adb: OpenAdb,
        jar: Callable[[], Path | None],
        *,
        session_factory: SessionFactory = ScrcpySession,
        player: Callable[[str], list[str]] = pw_play_command,
    ) -> None:
        self._adb, self._jar, self._factory, self._player = adb, jar, session_factory, player
        self._session: ScrcpySession | None = None
        self._proc: asyncio.subprocess.Process | None = None
        self._pump: asyncio.Task[None] | None = None
        self._backlog: deque[bytes] = deque()
        self._backlog_bytes = 0
        self._ready = asyncio.Event()
        self.output = "tablet"
        self.state = "tablet"
        self.detail = ""
        self.on_change: Callable[[], Awaitable[None]] | None = None  # e.g. tell the tablet

    def message(self) -> dict[str, Any]:
        message: dict[str, Any] = {
            "type": "tablet_audio_state",
            "output": self.output,
            "state": self.state,
        }
        return message | ({"detail": self.detail[:256]} if self.detail else {})

    @property
    def on_pc(self) -> bool:
        return self.output != "tablet"

    async def choose(self, output: str, sink: str | None = None) -> None:
        """``output`` is "tablet" or the PC output just made the default. The sound follows the
        PC's default output (``sink`` only pins it, for tests and special cases)."""
        if output == "tablet":
            await self.stop()
            return
        if self._proc is not None and self._proc.returncode is None and self._session is not None:
            self.output = output  # already playing on the default output, which follows
            return
        self.output, self.state, self.detail = output, "starting", ""
        await self._stop_player()
        if self._session is None:
            jar = self._jar()
            if jar is None:
                self.state, self.detail = "failed", NOT_READY
                return
            try:
                adb = await self._adb()
            except AdbError as exc:
                self.state, self.detail = "failed", str(exc)
                return
            session = self._factory(
                adb, jar, Options(video=False, audio=True), on_pcm=self._push,
                on_end=lambda reason: asyncio.get_running_loop().create_task(self._lost(reason)),
            )  # fmt: skip
            try:
                await session.start()
            except Exception as exc:
                self.state, self.detail = "failed", f"could not capture the tablet's sound: {exc}"
                return
            self._session = session
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *self._player(sink), stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                creationflags=platform.NO_WINDOW,
            )  # fmt: skip
        except OSError as exc:
            self.state, self.detail = "failed", f"pw-play unavailable: {exc}"
            return
        self._pump = asyncio.create_task(self._feed(self._proc))
        self.state = "playing"
        log.info("tablet sound on the PC", extra={"fields": {"output": output}})

    def _push(self, pcm: bytes) -> None:
        self._backlog.append(pcm)
        self._backlog_bytes += len(pcm)
        while self._backlog_bytes > MAX_SOUND_BACKLOG:
            self._backlog_bytes -= len(self._backlog.popleft())
        self._ready.set()

    async def _feed(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdin is not None
        with contextlib.suppress(ConnectionError, RuntimeError):
            while True:
                while not self._backlog:
                    self._ready.clear()
                    await self._ready.wait()
                chunk = self._backlog.popleft()
                self._backlog_bytes -= len(chunk)
                proc.stdin.write(chunk)
                await proc.stdin.drain()

    async def _lost(self, reason: str) -> None:
        await self.stop()
        self.state, self.detail = "failed", reason
        if self.on_change is not None:
            with contextlib.suppress(Exception):
                await self.on_change()

    async def _stop_player(self) -> None:
        pump, self._pump = self._pump, None
        if pump is not None:
            pump.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await pump
        proc, self._proc = self._proc, None
        if proc is not None and proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.terminate()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(proc.wait(), 2)
        self._backlog.clear()
        self._backlog_bytes = 0

    async def stop(self) -> None:
        """Back to the tablet: ending the capture lets the tablet play its own sound again."""
        await self._stop_player()
        session, self._session = self._session, None
        if session is not None:
            await session.stop()
        self.output, self.state, self.detail = "tablet", "tablet", ""
