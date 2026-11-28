"""Tablet screen mirrored to a PC display through the relay and viewer (PROTOCOL.md §7.5)."""

import asyncio
import json
import sys
from pathlib import Path

import pytest
from padbridge.display.outputs import Output
from padbridge.mirror.relay import MirrorChoice, MirrorRelay
from padbridge.protocol.framing import Channel, encode_frame
from padbridge.protocol.handshake import ClientHandshake
from padbridge.protocol.video import AccessUnit, chunk_access_unit
from padbridge.transport.server import HostServer

from tests.host.test_transport import KEY, KEYS, FakeTablet, until

FAKE_VIEWER = Path(__file__).with_name("fake_viewer.py")
TV = Output("HDMI-1", "TCL TV", 1920, 1080, 60.0, False)
LAPTOP = Output("eDP-1", "Built-in display", 1920, 1080, 60.0, True)
SPS = b"\x00\x00\x00\x01\x67\x42"
KEYFRAME = b"\x00\x00\x00\x01\x65" + bytes(70_000)  # spans two chunks
DELTA = b"\x00\x00\x00\x01\x41\x01"


def unit(epoch, data, key=False, config=False):
    return AccessUnit(epoch, 1, data, keyframe=key, config_only=config)


class Harness:
    def __init__(self, tmp_path, behaviour="ok"):
        self.out = tmp_path / "units.jsonl"
        cmd = [sys.executable, str(FAKE_VIEWER)]
        self.relay = MirrorRelay(
            command=lambda d, dec, interactive=False: [*cmd, d, dec, str(self.out), behaviour]
        )
        self.choice = MirrorChoice(tmp_path / "mirror.json")
        self.server = HostServer(KEYS.get, port=0, heartbeat_ms=2000,
                                 mirror=self.relay, mirror_choice=self.choice)  # fmt: skip

    async def __aenter__(self):
        await self.server.start()
        await self.server.set_displays([TV, LAPTOP])
        self.tablet = FakeTablet(self.server.port)
        await self.tablet.open()
        hs = ClientHandshake(
            "pad-01", KEY, capabilities=["video.h264", "video.mirror"],
            app_version="t", model="t", android_sdk=34,
        )  # fmt: skip
        await self.tablet.send(hs.receive_challenge(await self.tablet.recv()))
        self.session = hs.receive_welcome(await self.tablet.recv())
        return self

    async def __aexit__(self, *exc):
        self.tablet.close()
        await self.server.close()
        await self.relay.stop(None)

    async def send_unit(self, au):
        for frame in chunk_access_unit(au, channel=Channel.MIRROR):
            await self.tablet.send_raw(encode_frame(frame))

    def shown(self):
        if not self.out.exists():
            return []
        return [json.loads(line) for line in self.out.read_text().splitlines()]


async def test_mirror_reaches_the_viewer_with_sps_on_each_keyframe(tmp_path):
    async with Harness(tmp_path) as h:
        assert "video.mirror" in h.session.capabilities
        displays = await h.tablet.recv_until("displays")
        assert [d["id"] for d in displays["displays"]] == ["HDMI-1", "eDP-1"]
        assert displays["displays"][0]["default"] is True

        await h.tablet.send({"type": "mirror_start", "display": "HDMI-1", "stream_epoch": 1,
                             "codec": "h264", "width": 64, "height": 64, "fps": 30})  # fmt: skip
        assert (await h.tablet.recv_until("mirror_state"))["state"] == "starting"
        assert (await h.tablet.recv_until("mirror_keyframe_request"))["stream_epoch"] == 1
        assert h.server.mirroring

        await h.send_unit(unit(1, SPS, config=True))
        await h.send_unit(unit(1, DELTA))  # before any keyframe: dropped
        await h.send_unit(unit(0, KEYFRAME, key=True))  # old epoch: dropped
        await h.send_unit(unit(1, KEYFRAME, key=True))
        await h.send_unit(unit(1, DELTA))
        state = await h.tablet.recv_until("mirror_state")
        assert state == {"type": "mirror_state", "state": "showing", "display": "HDMI-1"}
        await until(lambda: len(h.shown()) == 2)
        first, second = h.shown()
        assert bytes.fromhex(first["hex"]) == SPS + KEYFRAME
        assert bytes.fromhex(second["hex"]) == DELTA
        assert first["decoder"] == "auto"
        assert h.choice.load() == "HDMI-1"

        await h.tablet.send({"type": "mirror_stop", "reason": "user"})
        assert (await h.tablet.recv_until("mirror_state"))["state"] == "stopped"
        assert not h.server.mirroring


async def test_unknown_display_fails_without_starting(tmp_path):
    async with Harness(tmp_path) as h:
        await h.tablet.send({"type": "mirror_start", "display": "HDMI-9", "stream_epoch": 1,
                             "codec": "h264", "width": 64, "height": 64})  # fmt: skip
        state = await h.tablet.recv_until("mirror_state")
        assert state["state"] == "failed" and "not connected" in state["detail"]
        assert not h.server.mirroring


async def test_lost_display_ends_the_mirror(tmp_path):
    async with Harness(tmp_path, "gone") as h:
        await h.tablet.send({"type": "mirror_start", "display": "HDMI-1", "stream_epoch": 1,
                             "codec": "h264", "width": 64, "height": 64})  # fmt: skip
        await h.send_unit(unit(1, KEYFRAME, key=True))
        while (state := await h.tablet.recv_until("mirror_state"))["state"] != "failed":
            pass
        assert state["detail"] == "display disconnected"
        await until(lambda: not h.server.mirroring)


async def test_crashed_viewer_restarts_on_the_cpu_decoder(tmp_path):
    async with Harness(tmp_path, "crash") as h:
        await h.tablet.send({"type": "mirror_start", "display": "HDMI-1", "stream_epoch": 1,
                             "codec": "h264", "width": 64, "height": 64})  # fmt: skip
        await h.send_unit(unit(1, SPS, config=True))
        await h.send_unit(unit(1, KEYFRAME, key=True))
        await until(lambda: (tmp_path / "units.runs").exists()
                    and (tmp_path / "units.runs").read_text() == "2", timeout=5)  # fmt: skip
        await asyncio.sleep(0.6)  # past the keyframe request rate limit
        await h.send_unit(unit(1, DELTA))  # the new viewer waits for a keyframe
        await h.send_unit(unit(1, KEYFRAME, key=True))
        await until(lambda: any(u["run"] == 2 for u in h.shown()), timeout=5)
        rerun = [u for u in h.shown() if u["run"] == 2]
        assert rerun[0]["decoder"] == "cpu"
        assert bytes.fromhex(rerun[0]["hex"]) == SPS + KEYFRAME
        assert h.server.mirroring


async def test_mirror_ends_when_the_tablet_disconnects(tmp_path):
    async with Harness(tmp_path) as h:
        await h.tablet.send({"type": "mirror_start", "display": "HDMI-1", "stream_epoch": 1,
                             "codec": "h264", "width": 64, "height": 64})  # fmt: skip
        await until(lambda: h.server.mirroring)
        h.tablet.close()
        await until(lambda: not h.server.mirroring, timeout=3)


async def test_mirror_frames_need_the_capability():
    srv = HostServer(KEYS.get, port=0, heartbeat_ms=100, mirror=MirrorRelay())
    await srv.start()
    try:
        tablet = FakeTablet(srv.port)  # asks only for video.h264 and input.touch
        await tablet.connect()
        frame = chunk_access_unit(unit(1, DELTA), channel=Channel.MIRROR)[0]
        await tablet.send_raw(encode_frame(frame))
        assert (await tablet.recv_until("error"))["code"] == "capability_missing"
        tablet.close()
    finally:
        await srv.close()


async def test_displays_update_reaches_the_tablet(tmp_path):
    async with Harness(tmp_path) as h:
        await h.tablet.recv_until("displays")
        await h.server.set_displays([LAPTOP])  # TV unplugged
        update = await h.tablet.recv_until("displays")
        assert [d["id"] for d in update["displays"]] == ["eDP-1"]


@pytest.mark.parametrize("content", ["", "{bad", '{"display": 5}'])
def test_mirror_choice_tolerates_bad_files(tmp_path, content):
    path = tmp_path / "mirror.json"
    path.write_text(content)
    assert MirrorChoice(path).load() is None
