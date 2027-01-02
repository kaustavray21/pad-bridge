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

    def run(self, backlogs):
        changes = []
        for backlog in backlogs:
            self.made += round(self.control.kbps * self.excess * 1000 / 8 * SAMPLE_SECONDS)
            self.sent += round(self.kbps * 1000 / 8 * SAMPLE_SECONDS)
            if (new := self.control.sample(backlog, self.made, self.sent)) is not None:
                changes.append(new)
        return changes


GOOD = [0] * WINDOW * RAISE_AFTER


def test_a_queue_that_stays_long_cuts_to_just_below_the_link_speed():
    assert Link(16000, 12000).run([5] * WINDOW) == [9000]
    assert Link(16000, 15000, excess=1.25).run([5] * WINDOW) == [9000]


def test_a_cut_is_followed_by_a_pause_while_the_old_frames_drain():
    link = Link(16000, 4000)
    assert link.run([5] * (WINDOW + SETTLE)) == [6400]  # one cut has a limit
    assert link.run([5] * WINDOW) == [3000]


def test_a_stall_of_up_to_a_second_changes_nothing():
    """Regression: half-second stalls on a good link halved the bitrate again and again."""
    stall = [3, 6, 9, 12, 15, 15, 15, 8, 2, 0]
    for offset in range(WINDOW):
        link = Link(16000, 16000)
        assert link.run([0] * offset + (stall + [0] * WINDOW) * 5) == []


def test_recovery_takes_few_changes():
    link = Link(16000, 6000)
    link.run([5] * WINDOW + [0] * SETTLE)
    assert link.control.kbps == 6400
    assert link.run(GOOD * 3) == [9600, 14400, 16000]
    assert link.run(GOOD * 3) == []


def test_steps_up_that_fail_are_tried_less_and_less_often():
    link = Link(16000, 6000)
    link.run([5] * WINDOW + [0] * SETTLE)
    assert link.run(GOOD) == [9600]
    link.run([5] * WINDOW + [0] * SETTLE)
    assert link.run(GOOD) == []
    assert len(link.run(GOOD)) == 1


def test_the_bitrate_has_a_floor_and_a_low_configured_one_is_kept():
    link = Link(16000, 100)
    link.run([9] * (WINDOW + SETTLE) * 5)
    assert link.control.kbps == MIN_KBPS
    assert Link(800, 500).run([9] * WINDOW * 5 + GOOD * 2) == []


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
    monkeypatch.setattr(server_module, "NO_VIDEO_SECONDS", 0.01)
    rates = []
    server = HostServer(
        KEYS.get, port=0, video=VideoFeed(),
        stream_info=lambda: {"codec": "h264", "width": 1280, "height": 720, "fps": 30},
        bitrate_kbps=16000, set_bitrate=rates.append,
    )  # fmt: skip
    await server.start()
    return server, rates


async def make_video(feed):
    while True:
        feed.stats.units_in += 1
        await asyncio.sleep(0)


async def test_only_wireless_video_is_fitted_and_the_target_returns_afterwards(
    monkeypatch, tmp_path
):

    server, rates = await fitting_server(monkeypatch)
    monkeypatch.setattr(VideoFeed, "waiting", 9)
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
        await asyncio.sleep(0.5)
        assert rates == []  # no video is made: a mirror runs, so nothing is known of the link
        encoder = asyncio.create_task(make_video(server.video))
        await until(lambda: MIN_KBPS in rates)
        encoder.cancel()
        assert rates[0] == 6400
        wireless.close()
        await until(lambda: rates[-1] == 16000)
    finally:
        await server.close()
