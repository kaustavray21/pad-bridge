"""Opens adb over Wi-Fi: Android's Wireless debugging (Android 11 and later).

The second screen and the tablet's sound run through adb. Over the cable it is simply there.
Over Wi-Fi, Android announces it under a port that changes, and only while Wireless debugging
is on. Only the device at the address of the current, authenticated session is ever used, and
the connection is closed again when that session ends.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from padbridge.nearby import NearbyBrowser
from padbridge.platform import WINDOWS
from padbridge.transport.adb import Adb, AdbError

log = logging.getLogger("padbridge.adb")

# The session waits for both, and ends after 5 s without an answer.
SEARCH_SECONDS, CONNECT_SECONDS = 2.0, 2.5
TURN_ON = "turn on Wireless debugging in the device's Developer options"
ALLOW = "connect the USB cable once and always allow this PC"


class _AdbBrowser(NearbyBrowser):
    KIND = "_adb-tls-connect._tcp"

    def __init__(self) -> None:
        super().__init__(lambda: None)

    def _read(self, name: str, address: str, port: int, txt: dict[str, str]) -> tuple[str, int]:
        return address, port

    def port(self, address: str) -> int | None:
        return next((port for host, port in self._found.values() if host == address), None)


def find_port(address: str, seconds: float = SEARCH_SECONDS) -> int | None:
    """The port where ``address`` offers adb, or None. Blocking."""
    if WINDOWS:
        from padbridge.windows.network import find_adb_port

        return find_adb_port(address, _AdbBrowser.KIND, seconds)
    from gi.repository import GLib

    context = GLib.MainContext.new()
    context.push_thread_default()  # so that Avahi's answers come to this thread
    browser = _AdbBrowser()
    try:
        browser.start()
        end = time.monotonic() + seconds
        while not browser.error and time.monotonic() < end:
            while context.iteration(False):
                pass
            if port := browser.port(address):
                return port
            time.sleep(0.05)
        return None
    finally:
        browser.stop()
        context.pop_thread_default()


class WifiAdb:
    """At most one adb connection over Wi-Fi. Blocking, so use it from a thread."""

    def __init__(
        self,
        make: Callable[[], Adb] = Adb,
        find: Callable[[str], int | None] = find_port,
    ) -> None:
        self._make, self._find = make, find
        self._lock = threading.Lock()  # the second screen and the sound may ask at once
        self._adb: Adb | None = None
        self._address = ""
        self._ours = False

    @property
    def is_open(self) -> bool:
        return self._adb is not None

    def open(self, address: str) -> Adb:
        """adb for the device at ``address``; AdbError says what to do about it."""
        with self._lock:
            adb = self._adb
            if adb is not None and self._address == address and adb.is_connected():
                return adb
            self._close()
            port = self._find(address)
            if port is None:
                raise AdbError(TURN_ON)
            adb = self._make()
            try:
                self._ours = adb.connect(f"{address}:{port}", CONNECT_SECONDS)
            except AdbError as exc:
                adb.disconnect()
                log.warning("adb over Wi-Fi refused", extra={"fields": {"detail": str(exc)}})
                raise AdbError(ALLOW) from None
            self._adb, self._address = adb, address
            log.info("adb over Wi-Fi open")
            return adb

    def close(self) -> None:
        with self._lock:
            self._close()

    def _close(self) -> None:
        adb, self._adb = self._adb, None
        if adb is not None and self._ours:  # leave a connection that someone else made
            adb.disconnect()
            log.info("adb over Wi-Fi closed")
