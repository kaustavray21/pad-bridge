"""Pairing over the local network: the open window and one attempt at a time (§5.5)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from padbridge.pairing import KeyStore
from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.handshake import device_id
from padbridge.protocol.pairing import HostPairing, PairedKey

log = logging.getLogger("padbridge.pairing")

WINDOW_SECONDS = 120.0
CONFIRM_SECONDS = 60.0
STEP_SECONDS = 5.0
MAX_FAILURES = 3

Message = dict[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]


class PairingWindow:
    """Opened by the user on the PC. Events tell the window or terminal what to show:
    ``code`` (code, device), ``failed`` (detail), ``paired`` (key_id, device), ``closed``."""

    def __init__(self, seconds: float = WINDOW_SECONDS, only: str | None = None) -> None:
        self.only = only  # the ID of the one device it is for
        self.events: asyncio.Queue[Message] = asyncio.Queue()
        self.deadline = time.monotonic() + seconds
        self.closed = False
        self.failures = 0
        self.busy = False
        self.answer: asyncio.Future[bool] | None = None

    @property
    def open(self) -> bool:
        return not self.closed and time.monotonic() < self.deadline

    def emit(self, event: str, **fields: Any) -> None:
        self.events.put_nowait({"event": event, **fields})

    def decide(self, accept: bool) -> None:
        """The user's answer on the PC to the code now shown; ignored when none is."""
        if self.answer is not None and not self.answer.done():
            self.answer.set_result(accept)

    def close(self, detail: str = "") -> None:
        if not self.closed:
            self.closed = True
            self.decide(False)
            self.emit("closed", detail=detail)


class PairingDesk:
    def __init__(
        self,
        keystore: KeyStore,
        fingerprint: Callable[[], bytes | None],
        host_name: str,
        on_paired: Callable[[str, str, str | None], None] = lambda key_id, name, device_id: None,
    ) -> None:
        self._keystore = keystore
        self._fingerprint = fingerprint
        self._host_name = host_name
        self._on_paired = on_paired
        self._window: PairingWindow | None = None

    def open(self, seconds: float = WINDOW_SECONDS, only: str | None = None) -> PairingWindow:
        if self._window is not None:
            self._window.close("pairing was opened again")
        self._window = PairingWindow(seconds, only)
        return self._window

    async def attempt(self, request: Message, receive: Receive, send: Send) -> None:
        """Serve one ``pair_request`` to its end. Raises ProtocolError when it fails."""
        window, fingerprint = self._window, self._fingerprint()
        if window is None or not window.open or window.busy or fingerprint is None:
            raise ProtocolError("pairing_closed", "pairing is not open on the PC")
        if window.only is not None and device_id(request.get("device")) != window.only:
            raise ProtocolError("pairing_closed", "the PC is pairing another device")
        window.busy = True
        try:
            paired, pairing = await self._run(window, fingerprint, request, receive, send)
        except (ProtocolError, ConnectionError, TimeoutError) as exc:
            detail = exc.detail if isinstance(exc, ProtocolError) else ""
            detail = detail or ("no answer" if isinstance(exc, TimeoutError) else "connection lost")
            log.warning("pairing failed", extra={"fields": {"detail": detail}})
            window.failures += 1
            window.emit("failed", detail=detail)
            if window.failures >= MAX_FAILURES:
                window.close("too many failed attempts")
            code = exc.code if isinstance(exc, ProtocolError) else "pairing_failed"
            raise ProtocolError(code, detail) from None
        else:
            log.info("paired", extra={"fields": {"key_id": paired.key_id, "name": pairing.name}})
            self._on_paired(paired.key_id, pairing.name, pairing.device_id)
            window.emit("paired", key_id=paired.key_id, device=pairing.name)
            window.close()
        finally:
            window.busy = False
            window.answer = None

    async def _run(
        self,
        window: PairingWindow,
        fingerprint: bytes,
        request: Message,
        receive: Receive,
        send: Send,
    ) -> tuple[PairedKey, HostPairing]:
        pairing = HostPairing(fingerprint, self._host_name)
        await send(pairing.receive_request(request))
        code = pairing.receive_reveal(await asyncio.wait_for(receive(), STEP_SECONDS))
        window.answer = answer = asyncio.get_running_loop().create_future()
        window.emit("code", code=code, device=pairing.name)
        await self._both_accept(answer, receive)
        if window.closed:
            raise ProtocolError("pairing_failed", "pairing was closed on the PC")
        paired = PairedKey(*self._keystore.create())
        self._keystore.save(paired.key_id, paired.key)
        try:
            await asyncio.wait_for(send(pairing.result(paired)), STEP_SECONDS)
        except (ConnectionError, TimeoutError):
            self._keystore.revoke(paired.key_id)
            raise
        if pairing.replaces is not None:
            self._keystore.revoke(pairing.replaces)
        return paired, pairing

    async def _both_accept(self, answer: asyncio.Future[bool], receive: Receive) -> None:
        """Return once both users accepted; raise on a refusal, a timeout, or a lost client."""

        async def client_side() -> None:
            message = await receive()
            if message.get("type") != "pair_confirm" or message.get("accepted") is not True:
                raise ProtocolError("pairing_failed", "refused on the device")
            confirmed.set()
            await receive()  # nothing more is due: this only notices a client that leaves
            raise ProtocolError("pairing_failed", "unexpected message")

        async def host_side() -> None:
            if not await answer:
                raise ProtocolError("pairing_failed", "refused on the PC")
            await confirmed.wait()

        confirmed = asyncio.Event()
        client, host = asyncio.create_task(client_side()), asyncio.create_task(host_side())
        try:
            async with asyncio.timeout(CONFIRM_SECONDS):
                done, _ = await asyncio.wait({client, host}, return_when=asyncio.FIRST_COMPLETED)
            for task in (client, host):  # a refusal or a lost client wins over an acceptance
                if task in done:
                    task.result()
        finally:
            for task in (client, host):
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, ProtocolError, ConnectionError):
                    await task
