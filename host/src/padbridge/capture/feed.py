"""Encoder -> tablet video feed with a GOP cache (PROTOCOL.md §7.2).

The cache holds the latest keyframe and every unit after it. A new client, a
client that sends ``keyframe_request``, or a client that falls behind gets the
cache, which is always decodable on its own. This matters because Mutter only
emits frames on screen changes: an idle desktop may not produce a new keyframe
for a long time.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from padbridge.capture.pipeline import EncodedUnit
from padbridge.protocol.video import AccessUnit

# ~0.5 s at 30 fps. A 1792x1280 keyframe takes a moment over USB; a 3-unit limit made
# every keyframe look like an overflow, so the feed kept dropping and forcing keyframes
# and the moving window barely reached the tablet (2026-11-22).
MAX_LIVE_BACKLOG = 15
FORCE_KEYFRAME_MIN_INTERVAL = 1.0
MAX_GOP_UNITS = 300
MAX_GOP_BYTES = 16 * 1024 * 1024


@dataclass
class FeedStats:
    units_in: int = 0
    bytes_in: int = 0
    units_sent: int = 0
    bytes_sent: int = 0
    replays: int = 0
    overflows: int = 0


class VideoFeed:
    """All methods run on the asyncio loop; use ``submit`` from encoder threads."""

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop | None = None,
        force_keyframe: Callable[[], None] = lambda: None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._loop = loop
        self._clock = clock
        self.force_keyframe = force_keyframe
        # True after an overflow or keyframe_request: send nothing until a fresh keyframe.
        self.skip_until_key = False
        self._last_forced = -FORCE_KEYFRAME_MIN_INTERVAL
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
        self.stats.bytes_in += len(unit.data)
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
        if self.skip_until_key:
            if not au.keyframe:
                # The request may have been rate-limited. The periodic keyframe is counted
                # in frames, so on an idle (2 fps) screen it can be 30 s away: ask again.
                self._force_if_due()
                return
            self.skip_until_key = False
            self._queue.clear()
        elif len(self._queue) >= MAX_LIVE_BACKLOG:
            # Client is behind. Never resend frames it already showed (that replays the
            # past: the window vanished/jumped on the tablet, 2026-11-22). Drop the backlog
            # and resume at a fresh keyframe requested from the encoder.
            self.stats.overflows += 1
            self.request_fresh_keyframe()
            return
        self._queue.append(au)
        self._ready.set()

    def request_fresh_keyframe(self) -> None:
        """Drop the backlog and resume at the encoder's next (forced) keyframe."""
        self._queue.clear()
        self.skip_until_key = True
        self._force_if_due()

    def _force_if_due(self) -> None:
        now = self._clock()
        if now - self._last_forced < FORCE_KEYFRAME_MIN_INTERVAL:
            return  # push() retries for as long as it is still waiting
        self._last_forced = now
        # Best effort: if forcing fails, the encoder's periodic keyframe still arrives.
        with contextlib.suppress(Exception):
            self.force_keyframe()

    def new_stream(self) -> int:
        """Start a new stream epoch (encoder restart); old units are discarded."""
        self.epoch += 1
        self.gop, self._gop_bytes = [], 0
        self._queue.clear()
        self.skip_until_key = False
        return self.epoch

    def subscribe(self) -> None:
        self.subscribed = True
        self.skip_until_key = False
        self.replay()

    def unsubscribe(self) -> None:
        self.subscribed = False
        self._queue.clear()

    def replay(self) -> None:
        """Queue the cached GOP for a client that has shown nothing yet (new subscriber)."""
        self._queue = deque(self.gop)
        self.stats.replays += 1
        if self._queue:
            self._ready.set()

    async def next(self) -> AccessUnit:
        while not self._queue:
            self._ready.clear()
            await self._ready.wait()
        unit = self._queue.popleft()
        self.stats.units_sent += 1
        self.stats.bytes_sent += len(unit.data)
        return unit

    @property
    def waiting(self) -> int:
        """Frames the client is behind; a dropped backlog counts until the stream resumes."""
        return MAX_LIVE_BACKLOG if self.skip_until_key else len(self._queue)

    @property
    def backlog(self) -> int:
        return len(self._queue)
