"""A private socket through which the window and the CLI open pairing on a running host.

JSON lines over a Unix socket that only this user can open. The client sends
``{"cmd": "pair"}``, then ``{"accept": true|false}`` for each code. The host sends the
events of ``PairingWindow``. Closing the connection closes pairing. With ``"device": ID`` only
that device may pair, and it is asked to over the network.

Other commands (``connect``, ``disconnect``, ``forget``) also name a ``device`` and get one
answer: ``done``, or ``closed`` with the reason.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import secrets
import socket
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

from padbridge import system
from padbridge.pairing import default_state_dir
from padbridge.transport.pairing_desk import WINDOW_SECONDS, PairingDesk

Event = dict[str, Any]
Command = Callable[[str], Awaitable[str]]
COMMAND_TIMEOUT = 25.0  # longer than the host waits for a device


def default_socket_path() -> Path:
    return default_state_dir() / "control.sock"


class ControlServer:
    def __init__(
        self,
        desk: PairingDesk,
        ready: Callable[[], Awaitable[str]],
        path: Path | None = None,
        *,
        commands: dict[str, Command] | None = None,
        ask: Callable[[str], Awaitable[str]] | None = None,
        asked: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        """``ready`` returns "" once devices can reach the host, or why they cannot. ``ask``
        asks a device to pair, with the same kind of answer; ``asked`` ends that."""
        self._commands = commands or {}
        self._ask, self._asked = ask, asked
        self._desk = desk
        self._ready = ready
        self._path = path or default_socket_path()
        self._server: asyncio.Server | None = None
        self._clients: set[asyncio.StreamWriter] = set()
        self._secret = ""

    async def start(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._path.unlink(missing_ok=True)  # single_instance: no other host uses it
        if system.WINDOWS:
            await self._start_on_loopback()
            return
        old = os.umask(0o177)
        try:
            self._server = await asyncio.start_unix_server(self._handle, str(self._path))
        finally:
            os.umask(old)

    async def _start_on_loopback(self) -> None:
        """Python has no Unix sockets on Windows. The file, in a folder that only this user can
        read, says where to connect and holds the secret to show there."""
        self._secret = secrets.token_hex(32)
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        port = self._server.sockets[0].getsockname()[1]
        self._path.write_text(json.dumps({"port": port, "secret": self._secret}))

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            for writer in list(self._clients):
                writer.close()
            self._path.unlink(missing_ok=True)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._clients.add(writer)
        try:
            if self._secret:
                shown = (await asyncio.wait_for(reader.readline(), 5)).strip()
                if not secrets.compare_digest(shown, self._secret.encode()):
                    return
            await self._pair(reader, writer)
        except (ConnectionError, TimeoutError, ValueError):
            pass
        finally:
            self._clients.discard(writer)
            writer.close()

    async def _pair(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        async def tell(event: Event) -> None:
            writer.write(json.dumps(event).encode() + b"\n")
            await writer.drain()

        request = json.loads(await reader.readline() or b"{}")
        command = request.get("cmd") if isinstance(request, dict) else None
        if command in self._commands:
            try:
                problem = await self._commands[command](str(request.get("device", "")))
            except (OSError, ValueError) as exc:
                problem = str(exc)
            await tell({"event": "closed" if problem else "done", "detail": problem})
            return
        if command != "pair":
            await tell({"event": "closed", "detail": "unknown command"})
            return
        problem = await self._ready()
        if problem:
            await tell({"event": "closed", "detail": problem})
            return
        only = request.get("device")
        if not isinstance(only, str):
            only = None
        window = self._desk.open(only=only)

        async def answers() -> None:
            try:
                while line := await reader.readline():
                    window.decide(json.loads(line).get("accept") is True)
            finally:
                window.close("cancelled")

        listening = asyncio.create_task(answers())
        try:
            if only is not None and self._ask is not None:
                problem = await self._ask(only)
                if problem:
                    await tell({"event": "closed", "detail": problem})
                    return
            await tell({"event": "open", "seconds": WINDOW_SECONDS})
            while True:
                try:
                    event = await asyncio.wait_for(window.events.get(), 1.0)
                except TimeoutError:
                    if not window.open and not window.busy:
                        window.close("nothing paired in time")
                    continue
                await tell(event)
                if event["event"] == "closed":
                    return
        finally:
            window.close("cancelled")
            if only is not None and self._asked is not None:
                await self._asked()
            listening.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await listening


class PairingClient:
    """The other end, for the window and the CLI. Blocking; raises OSError with no host."""

    def __init__(self, path: Path | None = None) -> None:
        path = path or default_socket_path()
        family = socket.AF_INET if system.WINDOWS else socket.AF_UNIX
        self._socket = socket.socket(family)
        try:
            if system.WINDOWS:
                where = json.loads(path.read_text())
                self._socket.connect(("127.0.0.1", where["port"]))
                self._socket.sendall(where["secret"].encode() + b"\n")
            else:
                self._socket.connect(str(path))
        except (OSError, ValueError, KeyError):
            self._socket.close()
            raise OSError("the PadBridge host is not running") from None

    def events(self, device: str | None = None) -> Iterator[Event]:
        """Open pairing, for one device only if its ID is given."""
        with contextlib.suppress(OSError), self._socket.makefile("r") as lines:
            request = {"cmd": "pair"} | ({"device": device} if device else {})
            self._socket.sendall(json.dumps(request).encode() + b"\n")
            for line in lines:
                yield json.loads(line)

    def answer(self, accept: bool) -> None:
        with contextlib.suppress(OSError):  # the attempt may already be over
            self._socket.sendall(json.dumps({"accept": accept}).encode() + b"\n")

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self._socket.shutdown(socket.SHUT_RDWR)
        self._socket.close()


def run_command(command: str, device: str, path: Path | None = None) -> str:
    """Blocking: ``connect`` (a device ID), ``disconnect``, or ``forget`` (a key ID). Returns
    "" when done, else why not."""
    try:
        client = PairingClient(path)
    except OSError as exc:
        return str(exc)
    try:
        client._socket.settimeout(COMMAND_TIMEOUT)
        client._socket.sendall(json.dumps({"cmd": command, "device": device}).encode() + b"\n")
        with client._socket.makefile("r") as lines:
            reply = json.loads(lines.readline() or "{}")
    except (OSError, ValueError) as exc:
        return str(exc)
    finally:
        client.close()
    return "" if reply.get("event") == "done" else reply.get("detail") or "no answer"
