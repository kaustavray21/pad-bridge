"""A private socket through which the window and the CLI open pairing on a running host.

JSON lines over a Unix socket that only this user can open. The client sends
``{"cmd": "pair"}``, then ``{"accept": true|false}`` for each code. The host sends the
events of ``PairingWindow``. Closing the connection closes pairing.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import socket
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

from padbridge.pairing import default_state_dir
from padbridge.transport.pairing_desk import WINDOW_SECONDS, PairingDesk

Event = dict[str, Any]


def default_socket_path() -> Path:
    return default_state_dir() / "control.sock"


class ControlServer:
    def __init__(
        self, desk: PairingDesk, ready: Callable[[], Awaitable[str]], path: Path | None = None
    ) -> None:
        """``ready`` returns "" once devices can reach the host, or why they cannot."""
        self._desk = desk
        self._ready = ready
        self._path = path or default_socket_path()
        self._server: asyncio.Server | None = None
        self._clients: set[asyncio.StreamWriter] = set()

    async def start(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._path.unlink(missing_ok=True)  # single_instance: no other host uses it
        old = os.umask(0o177)
        try:
            self._server = await asyncio.start_unix_server(self._handle, str(self._path))
        finally:
            os.umask(old)

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            for writer in list(self._clients):
                writer.close()
            self._path.unlink(missing_ok=True)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._clients.add(writer)
        try:
            await self._pair(reader, writer)
        except (ConnectionError, ValueError):
            pass
        finally:
            self._clients.discard(writer)
            writer.close()

    async def _pair(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        async def tell(event: Event) -> None:
            writer.write(json.dumps(event).encode() + b"\n")
            await writer.drain()

        if json.loads(await reader.readline() or b"{}").get("cmd") != "pair":
            await tell({"event": "closed", "detail": "unknown command"})
            return
        problem = await self._ready()
        if problem:
            await tell({"event": "closed", "detail": problem})
            return
        window = self._desk.open()

        async def answers() -> None:
            try:
                while line := await reader.readline():
                    window.decide(json.loads(line).get("accept") is True)
            finally:
                window.close("cancelled")

        listening = asyncio.create_task(answers())
        try:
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
            listening.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await listening


class PairingClient:
    """The other end, for the window and the CLI. Blocking; raises OSError with no host."""

    def __init__(self, path: Path | None = None) -> None:
        self._socket = socket.socket(socket.AF_UNIX)
        try:
            self._socket.connect(str(path or default_socket_path()))
        except OSError:
            self._socket.close()
            raise OSError("the PadBridge host is not running") from None

    def events(self) -> Iterator[Event]:
        with contextlib.suppress(OSError), self._socket.makefile("r") as lines:
            self._socket.sendall(b'{"cmd": "pair"}\n')
            for line in lines:
                yield json.loads(line)

    def answer(self, accept: bool) -> None:
        with contextlib.suppress(OSError):  # the attempt may already be over
            self._socket.sendall(json.dumps({"accept": accept}).encode() + b"\n")

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self._socket.shutdown(socket.SHUT_RDWR)
        self._socket.close()
