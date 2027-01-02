"""Protocol v1 TCP server: handshake, single-session policy, heartbeats (PROTOCOL.md §1, §5)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import socket
import ssl
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

from padbridge.audio import AudioBacklog
from padbridge.audio_outputs import SoundOutput, SoundOutputs, outputs_message
from padbridge.camera_hub import CameraHub
from padbridge.capture.bitrate import SAMPLE_SECONDS, BitrateControl
from padbridge.capture.feed import VideoFeed
from padbridge.diagnostics.status import Component, status_message
from padbridge.display.outputs import Output, displays_message
from padbridge.input.text_focus import Rect, TextFinder, TextWatch
from padbridge.input.touch import TouchInjector
from padbridge.mirror.relay import MirrorChoice, MirrorRelay
from padbridge.platform import WINDOWS
from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.framing import Channel, Frame, FrameDecoder, encode_frame
from padbridge.protocol.handshake import (
    HOST_CAPABILITIES,
    HostHandshake,
    Session,
    device_id,
    device_name,
)
from padbridge.protocol.messages import decode_message, encode_message
from padbridge.protocol.video import chunk_access_unit
from padbridge.second_screen.session import QUALITIES, SIZES, SecondScreen, TabletSound
from padbridge.transport.pairing_desk import PairingDesk
from padbridge.volume import SystemVolume, VolumeState, clamp_level

log = logging.getLogger("padbridge.transport")

KeyLookup = Callable[[str], bytes | None]
KEYFRAME_MIN_INTERVAL = 0.25
MAX_URL = 2048
PACKAGE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")
MAX_LAN_STRANGERS = 16  # network connections that have not authenticated yet
LAN_UNSENT_BYTES = 32 * 1024  # kept in the kernel beyond what is in flight
LAN_SEND_BUFFER = 256 * 1024  # on Windows; also holds what is on its way
NO_VIDEO_SECONDS = 1.0  # an idle screen still gives two pictures a second
WORK_SECONDS = 30.0  # the longest that handling one message may take
FIT_AFTER_SECONDS = 2.0  # the first pictures replay a cached GOP, which looks like a queue
MAX_THROTTLES = 256
VOLUME_POLL_SECONDS = 0.5  # picks up changes made on the PC itself


class AuthThrottle:
    """After max_failures within window seconds, refuse connections for lockout seconds."""

    def __init__(
        self,
        max_failures: int = 5,
        window: float = 60.0,
        lockout: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max, self._window, self._lockout, self._clock = max_failures, window, lockout, clock
        self._failures: deque[float] = deque()
        self._locked_until = 0.0

    def blocked(self) -> bool:
        return self._clock() < self._locked_until

    def record_failure(self) -> None:
        now = self._clock()
        self._failures.append(now)
        while self._failures and now - self._failures[0] > self._window:
            self._failures.popleft()
        if len(self._failures) >= self._max:
            self._locked_until = now + self._lockout
            self._failures.clear()


class AddressThrottle:
    """One AuthThrottle per client address, so one device cannot lock out another (§1.1)."""

    def __init__(self, new: Callable[[], AuthThrottle] = AuthThrottle) -> None:
        self._new = new
        self._by_address: dict[str, AuthThrottle] = {}

    def of(self, address: str) -> AuthThrottle:
        throttle = self._by_address.pop(address, None) or self._new()
        self._by_address[address] = throttle  # most recent last
        while len(self._by_address) > MAX_THROTTLES:
            self._by_address.pop(next(iter(self._by_address)))
        return throttle


class Connection:
    def __init__(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, *, lan: bool = False
    ) -> None:
        self.lan = lan  # over TLS from the local network, not adb
        if lan:
            # On a slow link, frames must wait in the video feed, which can drop them and
            # is watched by BitrateControl, not in the socket.
            writer.transport.set_write_buffer_limits(high=1)  # 0 would count an empty one as full
            option = (
                (socket.SOL_SOCKET, socket.SO_SNDBUF, LAN_SEND_BUFFER)  # the nearest thing
                if WINDOWS
                else (socket.IPPROTO_TCP, socket.TCP_NOTSENT_LOWAT, LAN_UNSENT_BYTES)
            )
            writer.get_extra_info("socket").setsockopt(*option)
        self.reader = reader
        self.writer = writer
        self.decoder = FrameDecoder()
        self.pending: deque[Frame] = deque()
        self.session: Session | None = None
        self.last_rx = time.monotonic()
        self.working = False  # a message is being handled, so nothing is read
        self.closed = asyncio.Event()
        self.close_reason = ""
        self.client: dict[str, Any] = {}
        self.started_at = 0.0
        self.rtt_ms: float | None = None
        self.geometry: dict[str, Any] | None = None
        self.video_task: asyncio.Task[None] | None = None
        self.last_replay = 0.0
        self.geometry_epochs: deque[int] = deque(maxlen=2)  # §6.2: latest two are valid
        self.input_dropped = 0
        self.text_watch: TextWatch | None = None
        self.audio = AudioBacklog()
        self.audio_task: asyncio.Task[None] | None = None
        self.volume_task: asyncio.Task[None] | None = None
        self.volume_sent: VolumeState | None = None
        self.volume_changes = 0  # a poll that overlaps a change may hold the old level
        self.mirror_sink: Callable[[Frame], None] | None = None  # channel 4 (§7.5)
        self.camera_sink: Callable[[Frame], None] | None = None  # channel 5 (§7.10)
        self._write_lock = asyncio.Lock()

    async def send_frames(self, frames: list[Frame]) -> None:
        """Send frames one at a time so control/input frames can interleave (§2.1)."""
        for frame in frames:
            data = encode_frame(frame)
            async with self._write_lock:
                self.writer.write(data)
                await self.writer.drain()

    @property
    def address(self) -> str:
        peer = self.writer.get_extra_info("peername")
        return peer[0] if peer else ""

    def describe(self) -> dict[str, Any]:
        """Session summary for the status snapshot (no secrets)."""
        assert self.session is not None
        return {
            "key_id": self.session.key_id,
            "session_id": self.session.session_id,
            "connected_for_s": round(time.monotonic() - self.started_at, 1),
            "capabilities": sorted(self.session.capabilities),
            "client": self.client,
            "route": "wireless" if self.lan else "usb",
            "rtt_ms": None if self.rtt_ms is None else round(self.rtt_ms, 2),
        }

    async def send(self, message: dict[str, Any]) -> None:
        data = encode_frame(encode_message(message))
        async with self._write_lock:
            if self.writer.is_closing():  # asyncio's TLS would fail with an AttributeError
                raise ConnectionResetError("closed")
            self.writer.write(data)
            await self.writer.drain()

    async def receive(self) -> dict[str, Any]:
        """The next JSON message. Mirror frames (§7.5) go to ``mirror_sink`` in wire order,
        so frames sent right after a mirror_start are handled after it."""
        while True:
            while not self.pending:
                chunk = await self.reader.read(65_536)
                if not chunk:
                    raise ConnectionResetError("peer closed")
                self.last_rx = time.monotonic()
                self.pending.extend(self.decoder.feed(chunk))
            frame = self.pending.popleft()
            if frame.channel not in (Channel.MIRROR, Channel.CAMERA):
                return decode_message(frame)
            mirror = frame.channel is Channel.MIRROR
            sink = self.mirror_sink if mirror else self.camera_sink
            if sink is None:
                name = "video.mirror" if mirror else "video.camera"
                raise ProtocolError("capability_missing", f"{name} not granted")
            sink(frame)

    async def close(self, reason: str, bye: str | None = None) -> None:
        if self.closed.is_set():
            return
        self.close_reason = reason
        self.closed.set()
        if bye:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self.send({"type": "bye", "reason": bye}), 1.0)
        self.writer.close()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(self.writer.wait_closed(), 1.0)
            return
        # A peer that vanished from Wi-Fi never acknowledges the close.
        self.writer.transport.abort()


class HostServer:
    def __init__(
        self,
        key_lookup: KeyLookup,
        *,
        bind_host: str = "127.0.0.1",
        port: int = 0,
        host_version: str = "",
        heartbeat_ms: int = 1000,
        handshake_timeout: float = 5.0,
        throttle: AuthThrottle | None = None,
        components: dict[str, Component] | None = None,
        on_change: Callable[[], None] | None = None,
        video: VideoFeed | None = None,
        stream_info: Callable[[], dict[str, Any] | None] | None = None,
        bitrate_kbps: int = 0,
        set_bitrate: Callable[[int], None] | None = None,
        touch: Callable[[], TouchInjector | None] | None = None,
        text_finder: Callable[[], TextFinder] | None = None,
        monitor_area: Callable[[], Rect | None] = lambda: None,
        volume: SystemVolume | None = None,
        mirror: MirrorRelay | None = None,
        mirror_choice: MirrorChoice | None = None,
        camera: CameraHub | None = None,
        camera_problem: Callable[[], str | None] = lambda: None,
        sound: SoundOutputs | None = None,
        open_url: Callable[[str], Awaitable[None]] | None = None,
        second_screen: SecondScreen | None = None,
        tablet_sound: TabletSound | None = None,
        pairing: PairingDesk | None = None,
        host_id: Callable[[], str | None] = lambda: None,
        host_name: str = "",
    ) -> None:
        self._key_lookup = key_lookup
        self._bind_host = bind_host
        self._port = port
        self._host_version = host_version
        self.heartbeat_ms = heartbeat_ms
        self._handshake_timeout = handshake_timeout
        self.throttle = throttle or AuthThrottle()
        self.lan_throttles = AddressThrottle()
        self._server: asyncio.Server | None = None
        self._lan: asyncio.Server | None = None
        self._lan_connections: set[Connection] = set()
        self.lan_port: int | None = None
        self.active: Connection | None = None
        self.port = 0
        self.sessions_started = 0
        self.components: dict[str, Component] = dict(components or {})
        self._on_change = on_change or (lambda: None)
        self.video = video
        self._stream_info = stream_info or (lambda: None)
        self._bitrate_kbps = bitrate_kbps
        self._set_bitrate = set_bitrate
        self._touch = touch or (lambda: None)
        self._text_finder = text_finder
        self._monitor_area = monitor_area
        self.volume = volume
        self.mirror = mirror
        self.camera = camera
        self._camera_problem = camera_problem
        self._mirror_choice = mirror_choice
        self.displays: list[Output] = []  # physical outputs, kept current by the host loop
        self.sound = sound
        self.sound_outputs: list[SoundOutput] = []  # kept current by the host loop
        self.sound_default: str | None = None
        self._open_url = open_url
        self.second_screen = second_screen
        self.tablet_sound = tablet_sound
        self._pairing = pairing
        self._host_id = host_id
        self._host_name = host_name
        if tablet_sound is not None:
            tablet_sound.on_change = self._send_tablet_sound

    async def start(self) -> int:
        """Listen on the preferred port, or an ephemeral one if it is taken."""
        try:
            self._server = await asyncio.start_server(self._handle, self._bind_host, self._port)
        except OSError:
            if self._port == 0:
                raise
            log.warning(
                "port busy; using an ephemeral port", extra={"fields": {"port": self._port}}
            )
            self._server = await asyncio.start_server(self._handle, self._bind_host, 0)
        self.port = self._server.sockets[0].getsockname()[1]
        log.info("listening", extra={"fields": {"bind": f"{self._bind_host}:{self.port}"}})
        return self.port

    async def start_lan(self, context: ssl.SSLContext, addresses: list[str], port: int) -> None:
        """Listen on the local network, TLS only (§1.1). Raises OSError if the port is taken:
        clients and firewall rules expect this port, so there is no fallback."""
        self._lan = await asyncio.start_server(
            self._handle_lan, addresses, port, ssl=context, ssl_handshake_timeout=5.0
        )
        self.lan_port = self._lan.sockets[0].getsockname()[1]

    async def stop_lan(self) -> None:
        server, self._lan, self.lan_port = self._lan, None, None
        if server is not None:
            server.close()
        for conn in list(self._lan_connections):
            await conn.close("wireless stopped", bye="shutdown")

    async def _handle_lan(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        strangers = sum(conn.session is None for conn in self._lan_connections)
        if self._lan is None or strangers >= MAX_LAN_STRANGERS:
            writer.transport.abort()
            return
        conn = Connection(reader, writer, lan=True)
        self._lan_connections.add(conn)
        try:
            await self._handle_connection(conn)
        finally:
            self._lan_connections.discard(conn)

    async def disconnect(self, key_id: str) -> bool:
        """End this device's session because the user asked: it stays away until told again."""
        conn = self.active
        if conn is None or conn.session is None or conn.session.key_id != key_id:
            return False
        await conn.close("disconnected on the PC", bye="user")
        return True

    async def close(self) -> None:
        await self.stop_lan()
        if self.active:
            await self.active.close("host shutdown", bye="shutdown")
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await self._handle_connection(Connection(reader, writer))

    async def _handle_connection(self, conn: Connection) -> None:
        try:
            await self._serve(conn)
        except ProtocolError as exc:
            log.warning(
                "protocol error", extra={"fields": {"code": exc.code, "detail": exc.detail}}
            )
            with contextlib.suppress(Exception):
                await asyncio.wait_for(conn.send(exc.to_message()), 1.0)
            if exc.fatal or conn.session is None:
                await conn.close(exc.code)
        except (ConnectionError, asyncio.IncompleteReadError, TimeoutError) as exc:
            await conn.close(type(exc).__name__ if not str(exc) else str(exc))
        finally:
            await conn.close(conn.close_reason or "closed")
            if self.active is conn:
                self.active = None
                self._on_change()
            if conn.session is not None:
                log.info(
                    "session ended",
                    extra={"fields": {"key_id": conn.session.key_id, "reason": conn.close_reason}},
                )

    async def _serve(self, conn: Connection) -> None:
        throttle = self.throttle
        if conn.lan:
            peer = conn.writer.get_extra_info("peername")
            throttle = self.lan_throttles.of(peer[0] if peer else "")
        if throttle.blocked():
            raise ProtocolError("auth_failed", "too many failed attempts; try again later")
        capabilities = HOST_CAPABILITIES
        if self.volume is None or not self.volume.available:
            capabilities = capabilities - {"control.volume"}
        if self.mirror is None:
            capabilities = capabilities - {"video.mirror"}
        if self.camera is None:
            capabilities = capabilities - {"video.camera"}
        if self.sound is None or not self.sound.available:
            capabilities = capabilities - {"audio.outputs"}
        if self._open_url is None:
            capabilities = capabilities - {"control.open_url"}
        if self.second_screen is None or self.mirror is None:
            capabilities = capabilities - {"display.second_screen"}
        if self._text_finder is None:
            capabilities = capabilities - {"input.text_focus"}
        if self.tablet_sound is None:
            capabilities = capabilities - {"audio.tablet_capture"}
        hs = HostHandshake(
            self._key_lookup,
            capabilities=capabilities,
            heartbeat_ms=self.heartbeat_ms,
            host_version=self._host_version,
            host_id=self._host_id(),
            host_name=self._host_name,
        )
        await conn.send(hs.challenge())
        try:
            hello = await asyncio.wait_for(conn.receive(), self._handshake_timeout)
        except TimeoutError:
            raise ConnectionError("handshake timeout") from None
        if hello["type"] == "pair_request":
            if not conn.lan or self._pairing is None:  # plain TCP must never carry a key
                raise ProtocolError("pairing_closed", "pairing needs a TLS connection")
            await self._pairing.attempt(hello, conn.receive, conn.send)
            await conn.close("paired")
            return
        try:
            welcome = hs.receive_hello(hello)
        except ProtocolError as exc:
            if exc.code == "auth_failed":
                throttle.record_failure()
            raise
        session = hs.session
        assert session is not None
        previous = self.active
        if previous and not previous.closed.is_set():
            if previous.session and previous.session.key_id != session.key_id:
                raise ProtocolError("busy", "another tablet is connected")
            # Same tablet reconnecting (e.g. cable replug): the new connection wins.
            await previous.close("replaced by new connection", bye="restart")
        conn.session = session
        conn.client = {
            "name": device_name(hello.get("device")),
            "id": device_id(hello.get("device")),
            "app_version": str(hello.get("app_version", ""))[:64],
            "model": str((hello.get("device") or {}).get("model", ""))[:64],
            "android_sdk": (hello.get("device") or {}).get("android_sdk"),
        }
        conn.started_at = time.monotonic()
        self.active = conn
        self.sessions_started += 1
        await conn.send(welcome)
        if self.components:
            await conn.send(status_message(self.components))
        self._on_change()
        log.info(
            "session started",
            extra={"fields": {"key_id": session.key_id, "session_id": session.session_id,
                              "route": "wireless" if conn.lan else "usb",
                              "capabilities": ",".join(sorted(session.capabilities))}},
        )  # fmt: skip
        if "audio.output" in session.capabilities:
            conn.audio_task = asyncio.create_task(self._pump_audio(conn))
        if "control.volume" in session.capabilities:
            conn.volume_task = asyncio.create_task(self._watch_volume(conn))
        if "video.camera" in session.capabilities and self.camera is not None:
            conn.camera_sink = self.camera.push
            await self.camera.attach(conn.send)
        if "video.mirror" in session.capabilities and self.mirror is not None:
            conn.mirror_sink = self.mirror.push
            await conn.send(self._displays_message())
        if "audio.outputs" in session.capabilities:
            assert self.sound is not None
            self.sound_outputs, self.sound_default = await self.sound.read(self._monitor_names())
            await conn.send(outputs_message(self.sound_outputs, self.sound_default))
        if "input.text_focus" in session.capabilities and self._text_finder is not None:
            conn.text_watch = TextWatch(self._text_finder(), self._monitor_area, conn.send)
        await self._run_session(conn)

    @property
    def wants_audio(self) -> bool:
        conn = self.active
        return bool(conn and conn.audio_task and not conn.closed.is_set())

    def push_audio(self, chunk: bytes) -> None:
        """PCM for the tablet's speakers (§7.3); dropped when no client plays audio."""
        if self.wants_audio:
            assert self.active is not None
            self.active.audio.push(chunk)

    async def _pump_audio(self, conn: Connection) -> None:
        with contextlib.suppress(ConnectionError, RuntimeError):
            while not conn.closed.is_set():
                chunk = await conn.audio.next()
                await conn.send_frames([Frame(Channel.AUDIO, chunk)])

    async def _send_volume(self, conn: Connection, state: VolumeState | None) -> None:
        if state is not None and state != conn.volume_sent and not conn.closed.is_set():
            conn.volume_sent = state
            await conn.send(state.to_message())

    async def _watch_volume(self, conn: Connection) -> None:
        """Send volume_state now and whenever the PC's volume changes (§7.4)."""
        assert self.volume is not None
        with contextlib.suppress(ConnectionError, RuntimeError):
            while not conn.closed.is_set():
                changes = conn.volume_changes
                state = await self.volume.read()
                if changes == conn.volume_changes:
                    await self._send_volume(conn, state)
                await asyncio.sleep(VOLUME_POLL_SECONDS)

    async def _on_volume(self, conn: Connection, message: dict[str, Any]) -> None:
        assert conn.session is not None
        if "control.volume" not in conn.session.capabilities or self.volume is None:
            raise ProtocolError("capability_missing", "control.volume not granted")
        level, muted = message.get("level"), message.get("muted")
        if level is None and muted is None:
            raise ProtocolError("invalid_message", "volume needs level or muted")
        if muted is not None and not isinstance(muted, bool):
            raise ProtocolError("invalid_message", "volume.muted must be a boolean")
        try:
            target = None if level is None else clamp_level(level)
        except ValueError as exc:
            raise ProtocolError("invalid_message", str(exc)) from None
        conn.volume_changes += 1
        state = await self.volume.apply(target, muted)
        log.debug("volume", extra={"fields": {"level": target, "muted": muted}})
        await self._send_volume(conn, state)

    @property
    def mirroring(self) -> bool:
        """The tablet shows its own screen (mirror or second screen), not the PC's."""
        second = self.second_screen is not None and self.second_screen.active
        return second or (self.mirror is not None and self.mirror.active)

    async def _send_tablet_sound(self) -> None:
        conn = self.active
        if conn is not None and self.tablet_sound is not None and not conn.closed.is_set():
            with contextlib.suppress(Exception):
                await conn.send(self.tablet_sound.message())

    async def _on_second_screen_start(self, conn: Connection, message: dict[str, Any]) -> None:
        self._granted(conn, "display.second_screen")
        assert self.second_screen is not None and self.mirror is not None
        display, quality = message.get("display"), message.get("quality", "balanced")
        size = message.get("size", "compact")
        if not isinstance(display, str) or quality not in QUALITIES or size not in SIZES:
            raise ProtocolError("invalid_message", "second_screen_start needs display and quality")
        output = next((o for o in self.displays if o.id == display), None)
        if output is None:
            failed = {"type": "second_screen_state", "state": "failed", "display": display[:64]}
            await conn.send(failed | {"detail": "that display is not connected"})
            return
        if self.mirror.active and self.mirror.kind == "mirror":
            await self.mirror.stop("replaced by the second screen")  # the tablet stops capturing
        if self._mirror_choice is not None:
            self._mirror_choice.save(display)
        await self.second_screen.start(conn.send, output, quality, size)
        self._on_change()

    async def _on_tablet_audio(self, conn: Connection, message: dict[str, Any]) -> None:
        self._granted(conn, "audio.tablet_capture")
        assert self.tablet_sound is not None
        output = message.get("output")
        if output == "tablet":
            await self.tablet_sound.choose("tablet", None)
        else:
            chosen = next((o for o in self.sound_outputs if o.id == output), None)
            if chosen is None or chosen.kind == "tablet":  # the tablet's own sink would loop
                raise ProtocolError("invalid_message", "unknown sound output for the tablet")
            # One choice for both: the output becomes the PC's (what GNOME's menu shows), and
            # the tablet's sound follows the PC's output from then on.
            if self.sound is not None:
                await self.sound.choose(chosen)
                await self.refresh_sound_outputs()
            await self.tablet_sound.choose(chosen.id)
        await conn.send(self.tablet_sound.message())

    def _displays_message(self) -> dict[str, Any]:
        preferred = self._mirror_choice.load() if self._mirror_choice else None
        return displays_message(self.displays, preferred)

    async def set_displays(self, outputs: list[Output]) -> None:
        """New list of physical outputs; tell a mirror-capable tablet when it changed."""
        if outputs == self.displays:
            return
        self.displays = list(outputs)
        conn = self.active
        if conn is not None and conn.mirror_sink is not None and not conn.closed.is_set():
            with contextlib.suppress(Exception):
                await conn.send(self._displays_message())

    def _granted(self, conn: Connection, capability: str) -> None:
        assert conn.session is not None
        if capability not in conn.session.capabilities:
            raise ProtocolError("capability_missing", f"{capability} not granted")

    async def set_sound_outputs(self, outputs: list[SoundOutput], default: str | None) -> None:
        """New list of PC sound outputs; tell the tablet when it or the default changed."""
        if outputs == self.sound_outputs and default == self.sound_default:
            return
        self.sound_outputs, self.sound_default = list(outputs), default
        if self.tablet_sound is not None and self.tablet_sound.on_pc:
            mine = next((o for o in outputs if o.id == default), None)
            if mine is None or mine.kind == "tablet":
                # The PC now plays on the tablet: the tablet's own sound would loop back.
                await self.tablet_sound.stop()
                await self._send_tablet_sound()
            elif self.tablet_sound.output != default:
                self.tablet_sound.output = default  # follows GNOME's choice
                await self._send_tablet_sound()
        conn = self.active
        session = conn.session if conn is not None and not conn.closed.is_set() else None
        if conn is not None and session is not None and "audio.outputs" in session.capabilities:
            with contextlib.suppress(Exception):
                await conn.send(outputs_message(self.sound_outputs, self.sound_default))

    def _monitor_names(self) -> dict[str, str]:
        return {o.product: o.name for o in self.displays if o.product}

    async def refresh_sound_outputs(self) -> None:
        if self.sound is not None:
            await self.set_sound_outputs(*await self.sound.read(self._monitor_names()))

    async def _on_audio_output(self, conn: Connection, message: dict[str, Any]) -> None:
        self._granted(conn, "audio.outputs")
        assert self.sound is not None
        chosen = next((o for o in self.sound_outputs if o.id == message.get("id")), None)
        if chosen is None:
            raise ProtocolError("invalid_message", "unknown sound output")
        await self.sound.choose(chosen)
        log.info("sound output", extra={"fields": {"output": chosen.name}})
        await self.refresh_sound_outputs()

    async def _on_open_url(self, conn: Connection, message: dict[str, Any]) -> None:
        self._granted(conn, "control.open_url")
        assert self._open_url is not None
        url = message.get("url")
        if (
            not isinstance(url, str)
            or not url.startswith("https://")
            or len(url) > MAX_URL
            or any(ch.isspace() or ord(ch) < 32 for ch in url)
        ):
            raise ProtocolError("invalid_message", "open_url needs an https:// link")
        log.info("opening a link on the PC", extra={"fields": {"host": url[8:].split("/")[0]}})
        await self._open_url(url)

    async def _on_camera_start(self, conn: Connection, message: dict[str, Any]) -> None:
        if conn.camera_sink is None or self.camera is None:
            raise ProtocolError("capability_missing", "video.camera not granted")
        epoch = message.get("stream_epoch")
        if type(epoch) is not int or epoch < 0 or message.get("codec") != "h264":
            raise ProtocolError("invalid_message", "camera_start needs stream_epoch and h264")
        rotation = message.get("rotation", 0)
        if type(rotation) is not int or rotation not in (0, 90, 180, 270):
            raise ProtocolError("invalid_message", "camera rotation must be 0, 90, 180 or 270")
        if problem := self._camera_problem():
            await conn.send({"type": "camera_state", "state": "failed", "detail": problem,
                             "stream_epoch": epoch})  # fmt: skip
            return
        await self.camera.start(epoch, rotation)
        self._on_change()

    async def _on_mirror_start(self, conn: Connection, message: dict[str, Any]) -> None:
        if conn.mirror_sink is None or self.mirror is None:
            raise ProtocolError("capability_missing", "video.mirror not granted")
        display, epoch = message.get("display"), message.get("stream_epoch")
        if not isinstance(display, str) or not isinstance(epoch, int) or epoch < 0:
            raise ProtocolError("invalid_message", "mirror_start needs display and stream_epoch")
        if message.get("codec") != "h264":
            raise ProtocolError("invalid_message", "mirror codec must be h264")
        if display not in {o.id for o in self.displays}:
            await conn.send({"type": "mirror_state", "state": "failed", "display": display[:64],
                             "detail": "that display is not connected"})  # fmt: skip
            return
        if self._mirror_choice is not None:
            self._mirror_choice.save(display)
        await self.mirror.start(conn.send, display, epoch)
        self._on_change()

    async def _run_session(self, conn: Connection) -> None:
        heartbeat = asyncio.create_task(self._heartbeat(conn))
        try:
            while not conn.closed.is_set():
                try:
                    message = await conn.receive()
                except ProtocolError as exc:
                    if exc.fatal:
                        raise
                    await conn.send(exc.to_message())
                    continue
                conn.working = True
                try:
                    await self._dispatch(conn, message)
                except ProtocolError as exc:
                    if exc.fatal:
                        raise
                    await conn.send(exc.to_message())
                finally:
                    conn.working = False
                    conn.last_rx = time.monotonic()
        finally:
            heartbeat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await heartbeat
            await self._stop_video(conn)
            if self.second_screen is not None and self.second_screen.serves(conn.send):
                await self.second_screen.stop(None)  # also when a new connection took over
                self._on_change()
            if conn.camera_sink is not None and self.camera is not None:
                conn.camera_sink = None
                if self.active in (None, conn):
                    await self.camera.detach()
            if conn.mirror_sink is not None and self.mirror is not None:
                conn.mirror_sink = None
                if self.active in (None, conn):
                    if self.second_screen is not None:
                        await self.second_screen.stop(None)
                    await self.mirror.stop(None)  # nobody to tell: the tablet is gone
                    self._on_change()
            if self.tablet_sound is not None and self.active in (None, conn):
                await self.tablet_sound.stop()  # the tablet plays its own sound again
            for task in (conn.audio_task, conn.volume_task):
                if task is not None:
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task
            if conn.text_watch is not None:
                await conn.text_watch.close()
            injector = self._touch()
            if injector is not None and self.active in (None, conn):
                injector.release_all()

    async def _dispatch(self, conn: Connection, message: dict[str, Any]) -> None:
        kind = message["type"]
        if kind == "ping":
            await conn.send(
                {
                    "type": "pong",
                    "t_us": time.monotonic_ns() // 1000,
                    "echo_t_us": message.get("t_us", 0),
                }
            )
        elif kind == "pong":
            echo = message.get("echo_t_us")
            if isinstance(echo, int) and echo > 0:
                rtt = (time.monotonic_ns() // 1000 - echo) / 1000
                if 0 <= rtt < 60_000:
                    conn.rtt_ms = rtt if conn.rtt_ms is None else 0.8 * conn.rtt_ms + 0.2 * rtt
        elif kind == "geometry":
            await self._on_geometry(conn, message)
        elif kind == "touch":
            await self._on_touch(conn, message)
        elif kind in ("key", "text"):
            await self._on_typed(conn, message)
        elif kind == "camera_start":
            await self._on_camera_start(conn, message)
        elif kind == "camera_stop":
            if conn.camera_sink is not None and self.camera is not None:
                await self.camera.stop("stopped on the tablet", message.get("stream_epoch"))
                self._on_change()
        elif kind == "mirror_start":
            if self.second_screen is not None and self.second_screen.active:
                await self.second_screen.stop("replaced by mirroring")
            await self._on_mirror_start(conn, message)
        elif kind == "second_screen_start":
            await self._on_second_screen_start(conn, message)
        elif kind == "second_screen_stop":
            if self.second_screen is not None and self.second_screen.active:
                await self.second_screen.stop("stopped on the tablet")
                self._on_change()
        elif kind == "second_screen_app":
            self._granted(conn, "display.second_screen")
            package = message.get("package")
            if not isinstance(package, str) or len(package) > 255 or not PACKAGE.match(package):
                raise ProtocolError("invalid_message", "second_screen_app needs a package name")
            assert self.second_screen is not None
            if not await self.second_screen.open_app(package):
                raise ProtocolError("not_ready", "the second screen is not running")
        elif kind == "second_screen_key":
            self._granted(conn, "display.second_screen")
            key = message.get("key")
            if key not in ("back", "home", "recents", "forward"):
                raise ProtocolError("invalid_message", "unknown second_screen_key")
            assert self.second_screen is not None
            await self.second_screen.key(key)
        elif kind == "tablet_audio":
            await self._on_tablet_audio(conn, message)
        elif kind == "mirror_stop":
            if conn.mirror_sink is not None and self.mirror is not None:
                await self.mirror.stop("stopped on the tablet")
                self._on_change()
        elif kind == "audio_output":
            await self._on_audio_output(conn, message)
        elif kind == "open_url":
            await self._on_open_url(conn, message)
        elif kind == "volume":
            await self._on_volume(conn, message)
        elif kind == "keyframe_request":
            # §7.2: at most one keyframe response per 250 ms; extra requests are ignored.
            now = time.monotonic()
            ready = self.video is not None and conn.video_task is not None
            if ready and now - conn.last_replay >= KEYFRAME_MIN_INTERVAL:
                conn.last_replay = now
                self.video.request_fresh_keyframe()
        elif kind == "bye":
            await conn.close(f"client bye ({message.get('reason', 'unspecified')})")
        elif kind == "error":
            log.warning("client error", extra={"fields": {"code": message.get("code")}})
            if message.get("fatal"):
                await conn.close(f"client error {message.get('code')}")
        else:
            log.debug("message not handled yet", extra={"fields": {"type": kind}})

    async def _on_geometry(self, conn: Connection, message: dict[str, Any]) -> None:
        """Acknowledge the client's geometry, then start video (PROTOCOL.md §5 step 4, §6)."""
        epoch = message.get("epoch")
        surface = message.get("surface")
        rect = message.get("content_rect")
        if (
            not isinstance(epoch, int)
            or not isinstance(surface, dict)
            or not isinstance(rect, dict)
        ):
            raise ProtocolError("invalid_message", "geometry needs epoch, surface, content_rect")
        conn.geometry = message
        conn.geometry_epochs.append(epoch)
        info = self._stream_info()
        width, height = (info["width"], info["height"]) if info else (1, 1)
        monitor = {
            "logical_width": width,
            "logical_height": height,
            "physical_width": width,
            "physical_height": height,
            "scale": 1.0,
        }
        ack = {"type": "geometry_ack", "epoch": epoch, "monitor": monitor}
        await conn.send(ack | {"calibration_applied": False})
        fields = {
            "epoch": epoch,
            "surface": f"{surface.get('w')}x{surface.get('h')}",
            "content": f"{rect.get('w')}x{rect.get('h')}",
        }
        log.info("geometry", extra={"fields": fields})
        if self.video is not None and info is not None and conn.video_task is None:
            await conn.send({"type": "stream_config", "stream_epoch": self.video.epoch, **info})
            self.video.subscribe()
            conn.video_task = asyncio.create_task(self._pump_video(conn))

    async def _on_touch(self, conn: Connection, message: dict[str, Any]) -> None:
        received = time.monotonic_ns()
        assert conn.session is not None
        if "input.touch" not in conn.session.capabilities:
            raise ProtocolError("capability_missing", "input.touch not granted")
        seq, contacts = message.get("seq"), message.get("contacts")
        if not isinstance(seq, int) or not isinstance(contacts, list) or not contacts:
            raise ProtocolError("invalid_message", "touch needs seq and contacts")
        injector = self._touch()
        if injector is None:
            status = "unavailable"
        elif not conn.geometry_epochs:
            status = "not_ready"
        elif message.get("epoch") not in conn.geometry_epochs:
            status = "stale_geometry"
        else:
            try:
                injector.apply(contacts)
                status = "accepted"
                if conn.text_watch is not None:
                    conn.text_watch.touched(contacts)
            except ValueError as exc:
                raise ProtocolError("invalid_message", str(exc)) from None
            except Exception as exc:
                log.warning("touch injection failed", extra={"fields": {"detail": str(exc)}})
                status = "unavailable"
        if status != "accepted":
            conn.input_dropped += 1
        if log.isEnabledFor(logging.DEBUG) and injector is not None:
            points = [(c.get("action"), injector.to_monitor(c.get("x", 0), c.get("y", 0)))
                      for c in contacts]  # fmt: skip
            log.debug("touch", extra={"fields": {"seq": seq, "status": status, "points": points}})
        await self._acknowledge(conn, seq, status, received)

    async def _acknowledge(self, conn: Connection, seq: int, status: str, received: int) -> None:
        await conn.send({
            "type": "input_ack",
            "up_to_seq": seq,
            "status": status,
            "host_latency_us": (time.monotonic_ns() - received) // 1000,
            "dropped": conn.input_dropped,
        })  # fmt: skip

    async def _on_typed(self, conn: Connection, message: dict[str, Any]) -> None:
        """``key`` and ``text`` (§8). What is typed never reaches the log."""
        received = time.monotonic_ns()
        kind = message["type"]
        self._granted(conn, "input.keyboard" if kind == "key" else "input.text")
        seq = message.get("seq")
        if not isinstance(seq, int):
            raise ProtocolError("invalid_message", f"{kind} needs seq")
        injector, status = self._touch(), "unavailable"
        if injector is not None:
            try:
                if kind == "key":
                    injector.keys.key(message.get("keysym"), message.get("pressed"))
                else:
                    injector.keys.text(message.get("text"))
                status = "accepted"
            except ValueError as exc:
                raise ProtocolError("invalid_message", str(exc)) from None
            except Exception as exc:
                log.warning("typing failed", extra={"fields": {"detail": str(exc)}})
        if status != "accepted":
            conn.input_dropped += 1
        await self._acknowledge(conn, seq, status, received)

    async def restart_stream(self, info: dict[str, Any], *, start_waiting: bool = False) -> None:
        """Announce a new stream epoch to a streaming client (§7.2). With ``start_waiting``,
        also start video for a client that sent geometry while no video was running."""
        conn = self.active
        if self.video is None or conn is None:
            return
        streaming = conn.video_task is not None
        if not streaming and not (start_waiting and conn.geometry is not None):
            return
        with contextlib.suppress(Exception):
            await conn.send({"type": "stream_config", "stream_epoch": self.video.epoch, **info})
        if not streaming:
            self.video.subscribe()
            conn.video_task = asyncio.create_task(self._pump_video(conn))

    async def _pump_video(self, conn: Connection) -> None:
        assert self.video is not None
        fit = asyncio.create_task(self._fit_bitrate()) if conn.lan and self._set_bitrate else None
        try:
            while not conn.closed.is_set():
                au = await self.video.next()
                await conn.send_frames(chunk_access_unit(au))
        except (ConnectionError, RuntimeError) as exc:
            log.debug("video pump stopped", extra={"fields": {"detail": str(exc)}})
        finally:
            if fit is not None:
                fit.cancel()

    async def _fit_bitrate(self) -> None:
        """Follow a wireless link's speed for as long as its video runs (§7.2)."""
        assert self.video is not None and self._set_bitrate is not None
        info = self._stream_info()
        control = BitrateControl(self._bitrate_kbps, info["fps"] if info else 30)
        try:
            await asyncio.sleep(FIT_AFTER_SECONDS)
            made, still = -1, 0
            while True:
                await asyncio.sleep(SAMPLE_SECONDS)
                stats = self.video.stats
                made, still = stats.units_in, still + 1 if stats.units_in == made else 0
                if still * SAMPLE_SECONDS > NO_VIDEO_SECONDS:
                    control.pause()  # a mirror or second screen runs instead
                    continue
                kbps = control.sample(self.video.waiting, stats.bytes_in, stats.bytes_sent)
                if kbps is not None:
                    self._set_bitrate(kbps)
                    log.info("video bitrate changed", extra={"fields": {"kbps": kbps}})
        finally:
            if control.kbps != control.target:
                self._set_bitrate(control.target)

    async def _stop_video(self, conn: Connection) -> None:
        task, conn.video_task = conn.video_task, None
        if task is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        if self.video is not None and (self.active is None or self.active is conn):
            self.video.unsubscribe()

    async def set_component(self, key: str, component: Component) -> None:
        """Update one component and push a status message to the client if it changed."""
        if self.components.get(key) == component:
            return
        self.components[key] = component
        self._on_change()
        if self.active and not self.active.closed.is_set():
            with contextlib.suppress(Exception):
                await self.active.send(status_message(self.components))

    async def _heartbeat(self, conn: Connection) -> None:
        interval = self.heartbeat_ms / 1000
        while not conn.closed.is_set():
            await asyncio.sleep(interval)
            # Nothing is read while a message is handled, which takes seconds for a second screen.
            limit = max(WORK_SECONDS, 5 * interval) if conn.working else 5 * interval
            if time.monotonic() - conn.last_rx > limit:
                await conn.close("heartbeat timeout")
                return
            # Bounded: a send to a peer that is gone never ends, and this loop must notice it.
            with contextlib.suppress(Exception):
                ping = {"type": "ping", "t_us": time.monotonic_ns() // 1000}
                await asyncio.wait_for(conn.send(ping), interval)
