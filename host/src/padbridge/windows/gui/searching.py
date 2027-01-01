"""Joins the shared search to this window: its network browser, threads, and timer."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from PySide6.QtCore import QTimer

from padbridge.nearby import Nearby
from padbridge.search import Search
from padbridge.windows.gui.work import on_main
from padbridge.windows.network import NearbyBrowser


class PatientBrowser:
    """Starts and stops a browser on a thread of its own, one after the other, because both
    can take a moment in which the window must not stand still."""

    def __init__(self, changed: Callable[[], None], make: Callable[..., Any] = NearbyBrowser):
        self._changed = changed
        self._run = 0  # what an earlier search still finds is not for this one
        self._browser = make(self._tell)
        self._worker = ThreadPoolExecutor(1, thread_name_prefix="padbridge-search")
        self.found: list[Nearby] = []
        self.error = ""

    def _tell(self) -> None:
        run, found, error = self._run, self._browser.found, self._browser.error

        def show(_result: Any) -> None:
            if run == self._run:
                self.found, self.error = found, error
                self._changed()

        on_main(show)

    def start(self) -> None:
        self._run += 1
        self.found, self.error = [], ""
        self._worker.submit(self._start)

    def _start(self) -> None:
        try:
            self._browser.start()
        except Exception as exc:  # never lost in a thread
            self._browser.error = str(exc) or type(exc).__name__
        self._tell()

    def stop(self) -> None:
        self._run += 1
        self._worker.submit(self._browser.stop)


def later(seconds: float, call: Callable[[], None]) -> Callable[[], None]:
    timer = QTimer(singleShot=True, interval=round(seconds * 1000))
    timer.timeout.connect(call)
    timer.start()
    return timer.stop


def make_search(on_change: Callable[[], None]) -> Search:
    browser = PatientBrowser(lambda: search.changed())
    search = Search(browser, later, on_change)
    return search
