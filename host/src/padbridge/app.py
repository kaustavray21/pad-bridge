"""Host runtime: server + ADB reverse supervision until SIGINT/SIGTERM."""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import logging
import os
import signal
from collections.abc import Iterator
from pathlib import Path

from padbridge import __version__
from padbridge.config import Config
from padbridge.pairing import KeyStore, default_state_dir
from padbridge.transport.adb import Adb, AdbError
from padbridge.transport.server import HostServer

log = logging.getLogger("padbridge.app")

ADB_POLL_SECONDS = 2.0


class ReverseSupervisor:
    """Keeps `adb reverse tcp:<device_port> tcp:<host_port>` in place.

    adb drops reverse rules when the cable is unplugged, so the rule is re-added
    whenever the tablet comes back. Only PadBridge's own rule is ever touched.
    """

    def __init__(self, adb: Adb, device_port: int, host_port: int) -> None:
        self.adb = adb
        self.device_port = device_port
        self.host_port = host_port
        self.state = "unknown"

    def check(self) -> str:
        try:
            if self.adb.serial is None or self.state != "ready":
                self.adb.select_device()
            if not self.adb.has_reverse(self.device_port, self.host_port):
                self.adb.reverse(self.device_port, self.host_port)
            state, detail = "ready", ""
        except AdbError as exc:
            state, detail = "waiting", str(exc)
        if state != self.state:
            fields = {"device_port": self.device_port, "host_port": self.host_port}
            if detail:
                fields["detail"] = detail
            log.info(f"adb reverse {state}", extra={"fields": fields})
            self.state = state
        return state

    def remove(self) -> None:
        if self.adb.serial:
            self.adb.remove_reverse(self.device_port)


class AlreadyRunning(RuntimeError):
    pass


@contextlib.contextmanager
def single_instance(lock_path: Path | None = None) -> Iterator[None]:
    """Hold an exclusive lock so two hosts never fight over the same adb reverse rule."""
    lock_path = lock_path or default_state_dir() / "host.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise AlreadyRunning("another PadBridge host is already running") from None
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
        yield
    finally:
        os.close(fd)  # releases the lock


async def run_host(
    config: Config, *, keystore: KeyStore | None = None, use_adb: bool = True
) -> int:
    keystore = keystore or KeyStore()
    if not keystore.key_ids():
        log.warning("no paired tablets; run `padbridge pair` first")
    # Install signal handlers before listening so an early SIGTERM still cleans up.
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    server = HostServer(
        keystore.get, bind_host=config.bind_host, port=config.port, host_version=__version__
    )
    try:
        await server.start()
    except OSError:
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.remove_signal_handler(sig)
        raise
    supervisor = (
        ReverseSupervisor(Adb(serial=config.adb_serial), config.port, server.port)
        if use_adb
        else None
    )
    try:
        while not stop.is_set():
            if supervisor:
                await asyncio.to_thread(supervisor.check)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), ADB_POLL_SECONDS)
    finally:
        log.info("host stopping")
        await server.close()
        if supervisor:
            await asyncio.to_thread(supervisor.remove)
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.remove_signal_handler(sig)
    return 0
