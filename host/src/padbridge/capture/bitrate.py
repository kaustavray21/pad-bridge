"""Fits the video bitrate to a wireless link (PROTOCOL.md §7.2).

The signal is how many frames wait to be sent. A good link also stalls for up to half a
second now and then, whatever the bitrate is (exp-007), so only a queue that stays long for
more than a second counts as a slow link. The speed at which frames then leave is the link's
own speed. It is compared with what the encoder really makes, which can be a third more than
it was asked for.

Changes are few and large: vah264enc starts over with a keyframe at every one.
"""

from __future__ import annotations

from collections import deque
from statistics import median_low

SAMPLE_SECONDS = 0.1
WINDOW = 20  # samples; most of them must be slow
SETTLE = 10  # samples ignored after a cut, while the larger frames before it drain
SLOW_SECONDS = 0.1  # of video waiting
HEADROOM = 0.75  # of the link's measured speed is used after a cut
CUT = (0.4, 0.85)  # the largest and smallest single cut
RAISE = 1.5
RAISE_AFTER = 5  # good windows before a step up; doubled each time a step up fails
MAX_RAISE_AFTER = 40
MIN_KBPS = 1500


class BitrateControl:
    def __init__(self, target_kbps: int, fps: int) -> None:
        self.target = target_kbps
        self.kbps = target_kbps
        self._floor = min(MIN_KBPS, target_kbps)
        self._slow_backlog = max(2, round(fps * SLOW_SECONDS))
        self._backlogs: deque[int] = deque(maxlen=WINDOW)
        self._totals: deque[tuple[int, int]] = deque(maxlen=WINDOW + 1)
        self._good = 0
        self._raise_after = RAISE_AFTER
        self._raised = False  # the last change was a step up
        self._settling = 0

    def sample(self, backlog: int, made: int, sent: int) -> int | None:
        """Call every SAMPLE_SECONDS with the feed's backlog and running totals (bytes made by
        the encoder and sent); returns the new bitrate when it should change."""
        self._totals.append((made, sent))
        if self._settling:
            self._settling -= 1
            return None
        self._backlogs.append(backlog)
        if len(self._backlogs) < WINDOW:
            return None
        if median_low(self._backlogs) >= self._slow_backlog:
            return self._cut()
        if self._backlogs[-1] >= self._slow_backlog:
            return None  # perhaps the start of a slow spell: keep watching
        self._backlogs.clear()
        self._good += 1
        if self._good < self._raise_after or self.kbps == self.target:
            return None
        self._raised = True
        return self._change(self.kbps * RAISE)

    def pause(self) -> None:
        """No video is made, so what waits says nothing about the link."""
        self._backlogs.clear()
        self._totals.clear()

    def _cut(self) -> int | None:
        (made_before, sent_before), (made, sent) = self._totals[0], self._totals[-1]
        fits = (sent - sent_before) / max(1, made - made_before)
        self._settling = SETTLE
        if self._raised:
            self._raise_after = min(MAX_RAISE_AFTER, self._raise_after * 2)
        self._raised = False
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
