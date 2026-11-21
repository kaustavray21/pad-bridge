"""Protocol v1 TCP server: handshake, single-session policy, heartbeats (PROTOCOL.md §1, §5)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections import deque
from collections.abc import Callable
from typing import Any

from padbridge.diagnostics.status import Component, status_message
from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.framing import Frame, FrameDecoder, encode_frame
from padbridge.protocol.handshake import HostHandshake, Session
from padbridge.protocol.messages import decode_message, encode_message

log = logging.getLogger("padbridge.transport")

KeyLookup = Callable[[str], bytes | None]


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


class Connection:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reader = reader
        self.writer = writer
        self.decoder = FrameDecoder()
        self.pending: deque[Frame] = deque()
        self.session: Session | None = None
        self.last_rx = time.monotonic()
        self.closed = asyncio.Event()
        self.close_reason = ""
        self.client: dict[str, Any] = {}
        self.started_at = 0.0
        self.rtt_ms: float | None = None
        self._write_lock = asyncio.Lock()

    def describe(self) -> dict[str, Any]:
        """Session summary for the status snapshot (no secrets)."""
        assert self.session is not None
        return {
            "key_id": self.session.key_id,
            "session_id": self.session.session_id,
            "connected_for_s": round(time.monotonic() - self.started_at, 1),
            "capabilities": sorted(self.session.capabilities),
            "client": self.client,
            "rtt_ms": None if self.rtt_ms is None else round(self.rtt_ms, 2),
        }

    async def send(self, message: dict[str, Any]) -> None:
        data = encode_frame(encode_message(message))
        async with self._write_lock:
            self.writer.write(data)
            await self.writer.drain()

    async def receive(self) -> dict[str, Any]:
        while not self.pending:
            chunk = await self.reader.read(65_536)
            if not chunk:
                raise ConnectionResetError("peer closed")
            self.last_rx = time.monotonic()
            self.pending.extend(self.decoder.feed(chunk))
        return decode_message(self.pending.popleft())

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
    ) -> None:
        self._key_lookup = key_lookup
        self._bind_host = bind_host
        self._port = port
        self._host_version = host_version
        self.heartbeat_ms = heartbeat_ms
        self._handshake_timeout = handshake_timeout
        self.throttle = throttle or AuthThrottle()
        self._server: asyncio.Server | None = None
        self.active: Connection | None = None
        self.port = 0
        self.sessions_started = 0
        self.components: dict[str, Component] = dict(components or {})
        self._on_change = on_change or (lambda: None)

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

    async def close(self) -> None:
        if self.active:
            await self.active.close("host shutdown", bye="shutdown")
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        conn = Connection(reader, writer)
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
        if self.throttle.blocked():
            raise ProtocolError("auth_failed", "too many failed attempts; try again later")
        hs = HostHandshake(
            self._key_lookup, heartbeat_ms=self.heartbeat_ms, host_version=self._host_version
        )
        await conn.send(hs.challenge())
        try:
            hello = await asyncio.wait_for(conn.receive(), self._handshake_timeout)
        except TimeoutError:
            raise ConnectionError("handshake timeout") from None
        try:
            welcome = hs.receive_hello(hello)
        except ProtocolError as exc:
            if exc.code == "auth_failed":
                self.throttle.record_failure()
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
                              "capabilities": ",".join(sorted(session.capabilities))}},
        )  # fmt: skip
        await self._run_session(conn)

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
                await self._dispatch(conn, message)
        finally:
            heartbeat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await heartbeat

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
        elif kind == "bye":
            await conn.close(f"client bye ({message.get('reason', 'unspecified')})")
        elif kind == "error":
            log.warning("client error", extra={"fields": {"code": message.get("code")}})
            if message.get("fatal"):
                await conn.close(f"client error {message.get('code')}")
        else:
            log.debug("message not handled yet", extra={"fields": {"type": kind}})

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
            if time.monotonic() - conn.last_rx > 5 * interval:
                await conn.close("heartbeat timeout")
                return
            with contextlib.suppress(Exception):
                await conn.send({"type": "ping", "t_us": time.monotonic_ns() // 1000})
