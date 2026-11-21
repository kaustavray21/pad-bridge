"""Encoder -> tablet video feed with a GOP cache (PROTOCOL.md §7.2).

The cache holds the latest keyframe and every unit after it. A new client, a
client that sends ``keyframe_request``, or a client that falls behind gets the
cache, which is always decodable on its own. This matters because Mutter only
emits frames on screen changes: an idle desktop may not produce a new keyframe
for a long time.
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass

from padbridge.capture.pipeline import EncodedUnit
from padbridge.protocol.video import AccessUnit

MAX_LIVE_BACKLOG = 3
MAX_GOP_UNITS = 300
MAX_GOP_BYTES = 16 * 1024 * 1024


@dataclass
class FeedStats:
    units_in: int = 0
    units_sent: int = 0
    replays: int = 0
    overflows: int = 0


class VideoFeed:
    """All methods run on the asyncio loop; use ``submit`` from encoder threads."""

    def __init__(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        self._loop = loop
        self.epoch = 1
        self.gop: list[AccessUnit] = []
        self._gop_bytes = 0
        self._queue: deque[AccessUnit] = deque()
        self._ready = asyncio.Event()
        self.subscribed = False
        self.stats = FeedStats()

    def submit(self, unit: EncodedUnit) -> None:
        """Thread-safe entry point for the GStreamer streaming thread."""
        loop = self._loop
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(self.push, unit)

    def push(self, unit: EncodedUnit) -> None:
        self.stats.units_in += 1
        au = AccessUnit(self.epoch, unit.pts_us, unit.data, keyframe=unit.keyframe)
        if au.keyframe:
            self.gop, self._gop_bytes = [au], len(au.data)
        elif self.gop:
            self.gop.append(au)
            self._gop_bytes += len(au.data)
            if len(self.gop) > MAX_GOP_UNITS or self._gop_bytes > MAX_GOP_BYTES:
                self.gop, self._gop_bytes = [], 0  # unusable until the next keyframe
        if not self.subscribed:
            return
        if not self.gop:
            return  # nothing decodable to send yet
        if len(self._queue) >= len(self.gop) + MAX_LIVE_BACKLOG:
            # Client is behind: replace the backlog with the (shorter) decodable GOP.
            self._queue = deque(self.gop)
            self.stats.overflows += 1
        else:
            self._queue.append(au)
        self._ready.set()

    def new_stream(self) -> int:
        """Start a new stream epoch (encoder restart); old units are discarded."""
        self.epoch += 1
        self.gop, self._gop_bytes = [], 0
        self._queue.clear()
        return self.epoch

    def subscribe(self) -> None:
        self.subscribed = True
        self.replay()

    def unsubscribe(self) -> None:
        self.subscribed = False
        self._queue.clear()

    def replay(self) -> None:
        """Queue the cached GOP (new client or keyframe_request)."""
        self._queue = deque(self.gop)
        self.stats.replays += 1
        if self._queue:
            self._ready.set()

    async def next(self) -> AccessUnit:
        while not self._queue:
            self._ready.clear()
            await self._ready.wait()
        self.stats.units_sent += 1
        return self._queue.popleft()

    @property
    def backlog(self) -> int:
        return len(self._queue)
