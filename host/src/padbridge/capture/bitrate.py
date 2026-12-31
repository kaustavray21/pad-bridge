"""Fits the video bitrate to a wireless link (PROTOCOL.md §7.2).

The signal is how many frames wait to be sent. Short radio stalls are ignored: at a good
signal they come whatever the bitrate is (exp-007), so lowering it would only blur the
picture. A queue that stays long means the link is too slow for the video, and then the
speed at which frames leave is the link's own speed. It is compared with what the encoder
really makes, which can be a third more than it was asked for.
"""

from __future__ import annotations

from collections import deque
from statistics import median_low

SAMPLE_SECONDS = 0.1
WINDOW = 10  # samples per decision: one second
SETTLE = 10  # samples ignored after a cut, while the larger frames before it drain
SLOW_SECONDS = 0.1  # of video waiting, for most of the window
HEADROOM = 0.75  # of the link's measured speed is used after a cut
CUT = (0.5, 0.85)  # the largest and smallest single cut
RAISE = 1.1
RAISE_AFTER = 5  # good windows before each step up
MIN_KBPS = 1500


class BitrateControl:
    def __init__(self, target_kbps: int, fps: int) -> None:
        self.target = target_kbps
        self.kbps = target_kbps
        self._floor = min(MIN_KBPS, target_kbps)
        self._slow_backlog = max(2, round(fps * SLOW_SECONDS))
        self._backlogs: deque[int] = deque(maxlen=WINDOW)
        self._totals: deque[tuple[int, int]] = deque(maxlen=WINDOW + 1)
        self._overflows: int | None = None
        self._good = 0
        self._settling = 0

    def sample(self, backlog: int, overflows: int, made: int, sent: int) -> int | None:
        """Call every SAMPLE_SECONDS with the feed's backlog and running totals (bytes made by
        the encoder and sent); returns the new bitrate when it should change."""
        dropped = self._overflows is not None and overflows > self._overflows
        self._overflows = overflows
        self._totals.append((made, sent))
        if self._settling:
            self._settling -= 1
            return None
        if dropped:
            return self._cut()
        self._backlogs.append(backlog)
        if len(self._backlogs) < WINDOW:
            return None
        if median_low(self._backlogs) >= self._slow_backlog:
            return self._cut()
        self._backlogs.clear()
        self._good += 1
        return self._change(self.kbps * RAISE) if self._good >= RAISE_AFTER else None

    def _cut(self) -> int | None:
        (made_before, sent_before), (made, sent) = self._totals[0], self._totals[-1]
        fits = (sent - sent_before) / max(1, made - made_before)
        self._settling = SETTLE
        largest, smallest = CUT
        return self._change(self.kbps * min(smallest, max(largest, HEADROOM * fits)))

    def _change(self, kbps: float) -> int | None:
        self._backlogs.clear()
        self._good = 0
        new = max(self._floor, min(self.target, round(kbps)))
        if new == self.kbps:
            return None
        self.kbps = new
        return new
