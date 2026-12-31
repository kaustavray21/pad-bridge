"""Fitting the video bitrate to a wireless link (§7.2)."""

import asyncio

from padbridge.capture.bitrate import (
    MIN_KBPS,
    RAISE_AFTER,
    SAMPLE_SECONDS,
    SETTLE,
    WINDOW,
    BitrateControl,
)
from padbridge.capture.feed import VideoFeed
from padbridge.transport import server as server_module
from padbridge.transport.identity import load_or_create
from padbridge.transport.lan import LanListener
from padbridge.transport.server import HostServer
from test_lan import LOCAL, WirelessTablet
from test_transport import KEYS, FakeTablet, until


class Link:
    """A control whose link carries ``kbps``, with an encoder that makes ``excess`` times
    what it is asked for."""

    def __init__(self, target, kbps, excess=1.0):
        self.control, self.kbps, self.excess = BitrateControl(target, 30), kbps, excess
        self.made = self.sent = 0

    def run(self, backlogs, overflows=0):
        changes = []
        for backlog in backlogs:
            self.made += round(self.control.kbps * self.excess * 1000 / 8 * SAMPLE_SECONDS)
            self.sent += round(self.kbps * 1000 / 8 * SAMPLE_SECONDS)
            if (new := self.control.sample(backlog, overflows, self.made, self.sent)) is not None:
                changes.append(new)
        return changes


def test_a_queue_that_stays_long_cuts_to_just_below_the_link_speed():
    assert Link(16000, 12000).run([5] * WINDOW) == [9000]
    assert Link(16000, 15000, excess=1.25).run([5] * WINDOW) == [9000]


def test_a_cut_is_followed_by_a_pause_while_the_old_frames_drain():
    link = Link(16000, 6000)
    assert link.run([5] * (WINDOW + SETTLE)) == [8000]  # never more than half at once
    assert link.run([5] * WINDOW) == [4500]


def test_a_short_stall_changes_nothing():
    assert Link(16000, 16000).run([0, 0, 0, 9, 12, 8, 4, 0, 0, 0] * 3) == []


def test_lost_frames_cut_the_bitrate_without_waiting_for_a_window():
    link = Link(16000, 1000)
    assert link.run([15], overflows=3) == []  # drops from before this link do not count
    assert link.run([0], overflows=4) == [8000]
    assert link.run([15] * SETTLE, overflows=5) == []
    assert link.run([15], overflows=6) == [4000]


def test_the_bitrate_has_a_floor_and_returns_slowly_to_the_target():
    link = Link(16000, 100)
    link.run([9] * (WINDOW + SETTLE) * 10)
    assert link.control.kbps == MIN_KBPS
    assert link.run([0] * (SETTLE + WINDOW * RAISE_AFTER)) == [round(MIN_KBPS * 1.1)]
    assert link.run([0] * WINDOW * RAISE_AFTER * 40)[-1] == 16000
    assert link.run([0] * WINDOW * RAISE_AFTER) == []


def test_a_low_configured_bitrate_is_never_raised():
    link = Link(800, 500)
    assert link.run([9] * WINDOW * 5 + [0] * WINDOW * RAISE_AFTER * 2) == []


async def video_session(tablet, server):
    await tablet.connect()
    await until(lambda: server.active is not None)
    rect = {"x": 0, "y": 0, "w": 100, "h": 100}
    await tablet.send(
        {"type": "geometry", "epoch": 1, "surface": {"w": 100, "h": 100}, "content_rect": rect}
    )
    await until(lambda: server.active.video_task is not None)


async def fitting_server(monkeypatch):
    monkeypatch.setattr(server_module, "FIT_AFTER_SECONDS", 0)
    monkeypatch.setattr(server_module, "SAMPLE_SECONDS", 0.002)
    rates = []
    server = HostServer(
        KEYS.get, port=0, video=VideoFeed(),
        stream_info=lambda: {"codec": "h264", "width": 1280, "height": 720, "fps": 30},
        bitrate_kbps=16000, set_bitrate=rates.append,
    )  # fmt: skip
    await server.start()
    return server, rates


async def test_only_wireless_video_is_fitted_and_the_target_returns_afterwards(
    monkeypatch, tmp_path
):

    server, rates = await fitting_server(monkeypatch)
    monkeypatch.setattr(VideoFeed, "backlog", 9)
    try:
        usb = FakeTablet(server.port)
        await video_session(usb, server)
        await asyncio.sleep(0.1)
        assert rates == []
        usb.close()
        listener = LanListener(
            server, 0,
            identity=lambda: load_or_create(tmp_path / "id.pem"), addresses=lambda _only: LOCAL,
        )  # fmt: skip
        await listener.update(True)
        wireless = WirelessTablet(server.lan_port)
        await video_session(wireless, server)
        await until(lambda: MIN_KBPS in rates)
        assert rates[0] == 8000
        wireless.close()
        await until(lambda: rates[-1] == 16000)
    finally:
        await server.close()
