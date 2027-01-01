"""Tells the client when a tap has put the cursor into a text box, and where that box is, so
that it can offer its keyboard there (PROTOCOL.md §8.1). Which box has the cursor comes from the
desktop: ``ibus_focus`` on GNOME, ``windows.text_focus`` on Windows."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any, NamedTuple, Protocol

log = logging.getLogger("padbridge.input")

LOOK_AFTER = (0.12, 0.15, 0.25, 0.4, 0.6)  # an app may take a moment to react to the tap
WATCH_SECONDS = 0.3
TAP_SLOP = 0.02  # of the picture; further is a drag


class Rect(NamedTuple):
    """Desktop coordinates."""

    x: float
    y: float
    w: float
    h: float

    def holds(self, x: float, y: float) -> bool:
        return self.x <= x < self.x + self.w and self.y <= y < self.y + self.h


class TextFinder(Protocol):
    """Blocking calls, made from worker threads, except ``mark``."""

    def open(self) -> None: ...

    def mark(self) -> int:
        """The moment before a tap, for ``find``."""

    def find(self, x: float, y: float, mark: int) -> Rect | None:
        """The text box that a tap here has put the cursor into."""

    def current(self) -> Rect | None:
        """The text box that has the cursor now."""

    def close(self) -> None: ...


def message(rect: Rect | None, area: Rect) -> dict[str, Any]:
    """``text_focus`` with the part of the box that is on the client's monitor."""
    if rect is None:
        return {"type": "text_focus", "active": False}
    left, top = max(rect.x, area.x), max(rect.y, area.y)
    right = min(max(rect.x + rect.w, left), area.x + area.w)
    bottom = min(max(rect.y + rect.h, top), area.y + area.h)
    return {"type": "text_focus", "active": True, "rect": {
        "x": round((left - area.x) / area.w, 5), "y": round((top - area.y) / area.h, 5),
        "w": round((right - left) / area.w, 5), "h": round((bottom - top) / area.h, 5),
    }}  # fmt: skip


def _off(rect: Rect | None, area: Rect) -> bool:
    """No text box, or one on another monitor."""
    return rect is None or not area.holds(rect.x, rect.y + rect.h / 2)


class TextWatch:
    """For one connection. ``area`` is the client's monitor on the desktop."""

    def __init__(
        self,
        finder: TextFinder,
        area: Callable[[], Rect | None],
        send: Callable[[dict[str, Any]], Awaitable[None]],
        *,
        look_after: tuple[float, ...] = LOOK_AFTER,
        watch_seconds: float = WATCH_SECONDS,
    ) -> None:
        self._finder, self._area, self._send = finder, area, send
        self._look_after, self._watch_seconds = look_after, watch_seconds
        self._down: dict[int, tuple[float, float]] = {}
        self._tap: tuple[float, float, int] | None = None
        self._task: asyncio.Task[None] | None = None
        self._opening = asyncio.create_task(asyncio.to_thread(finder.open))
        self.shown: dict[str, Any] | None = None

    def touched(self, contacts: list[dict[str, Any]]) -> None:
        """Contacts that were just injected."""
        for contact in contacts:
            slot, action = contact["id"], contact["action"]
            x, y = contact.get("x", 0.0), contact.get("y", 0.0)
            if action == "down":
                self._tap = None if self._down else (x, y, self._finder.mark())
                self._down[slot] = (x, y)
                continue
            start = self._down.get(slot)
            if start is None:
                continue
            if action == "cancel" or max(abs(x - start[0]), abs(y - start[1])) > TAP_SLOP:
                self._tap = None
            if action in ("up", "cancel"):
                del self._down[slot]
                if self._tap is not None and not self._down:
                    self._restart(self._tap)
                    self._tap = None

    def _restart(self, tap: tuple[float, float, int]) -> None:
        if self._task is not None:
            self._task.cancel()
        self._task = asyncio.create_task(self._follow(*tap))

    async def _follow(self, x: float, y: float, mark: int) -> None:
        missing = 0
        try:
            for wait in self._look_after:
                await asyncio.sleep(wait)
                area = await asyncio.to_thread(self._area)
                if area is None:
                    continue
                at = (area.x + x * area.w, area.y + y * area.h)
                rect = await asyncio.to_thread(self._finder.find, *at, mark)
                if rect is not None and not _off(rect, area):
                    await self._show(rect, area, tapped=True)
                    break
                if self.shown is not None:
                    left = _off(await asyncio.to_thread(self._finder.current), area)
                    missing = missing + 1 if left else 0
                    if missing > 1:  # the tap took the cursor away; no need to look longer
                        await self._show(None, area)
            missing = 0
            while self.shown is not None:
                await asyncio.sleep(self._watch_seconds)
                area = await asyncio.to_thread(self._area)
                rect = await asyncio.to_thread(self._finder.current)
                if area is None or rect is None or _off(rect, area):
                    missing += 1  # the cursor is nowhere for a moment while it changes boxes
                    if missing > 1:
                        await self._show(None, area or Rect(0, 0, 1, 1))
                else:
                    missing = 0
                    await self._show(rect, area)
        except (ConnectionError, RuntimeError) as exc:
            log.debug("text focus stopped", extra={"fields": {"detail": str(exc)}})
        except Exception as exc:  # the keyboard is an extra; never end the session for it
            log.warning("text focus failed", extra={"fields": {"detail": str(exc)}})

    async def _show(self, rect: Rect | None, area: Rect, *, tapped: bool = False) -> None:
        """``tapped`` also repeats the same place: the user may have closed the keyboard."""
        now = message(rect, area)
        if tapped or now != self.shown:
            self.shown = now if rect is not None else None
            await self._send(now | {"tapped": True} if tapped else now)

    async def close(self) -> None:
        for task in (self._task, self._opening):
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        await asyncio.to_thread(self._finder.close)
