"""The tablet's camera as a camera of the PC (PROTOCOL.md §7.10)."""

import json
import os
import sys
from pathlib import Path

import pytest
from padbridge import camera
from padbridge.camera_hub import CameraHub, users
from padbridge.linux.camera_setup import install_extension
from padbridge.protocol.framing import Channel, encode_frame
from padbridge.protocol.handshake import ClientHandshake
from padbridge.protocol.video import chunk_access_unit
from padbridge.transport.server import HostServer

from tests.host.test_mirror import DELTA, KEYFRAME, SPS, unit
from tests.host.test_transport import KEY, KEYS, FakeTablet, until

START = {"type": "camera_start", "stream_epoch": 1, "codec": "h264", "width": 64, "height": 64,
         "fps": 30, "rotation": 90}  # fmt: skip


FAKE = Path(__file__).with_name("fake_camera.py")


class Rig:
    def __init__(self, tmp_path):
        self.out, self.orders = tmp_path / "out.jsonl", tmp_path / "orders"
        self.there, self.problem = False, None
        command = [sys.executable, str(FAKE), str(self.out), str(self.orders)]
        self.hub = CameraHub(command=lambda: command,
                             ready=lambda: True, on_tablet=lambda: self.there)  # fmt: skip
        self.server = HostServer(KEYS.get, port=0, heartbeat_ms=2000, camera=self.hub,
                                 camera_problem=lambda: self.problem)  # fmt: skip

    async def connect(self):
        self.tablet = FakeTablet(self.server.port)
        await self.tablet.open()
        hs = ClientHandshake("pad-01", KEY, capabilities=["video.h264", "video.camera"],
                             app_version="t", model="t", android_sdk=34)  # fmt: skip
        await self.tablet.send(hs.receive_challenge(await self.tablet.recv()))
        assert "video.camera" in hs.receive_welcome(await self.tablet.recv()).capabilities

    def app(self, line):
        """An app on the PC starts or stops using a camera."""
        with self.orders.open("a") as f:
            f.write(line + "\n")

    async def wanted(self):
        return (await self.tablet.recv_until("camera_wanted"))["wanted"]

    async def send(self, au):
        for frame in chunk_access_unit(au, channel=Channel.CAMERA):
            await self.tablet.send_raw(encode_frame(frame))

    def got(self, kind):
        lines = self.out.read_text().splitlines() if self.out.exists() else []
        return [v for k, v in map(json.loads, lines) if k == kind]


@pytest.fixture
async def rig(tmp_path):
    r = Rig(tmp_path)
    await r.server.start()
    r.hub.open()
    await r.connect()
    assert await r.wanted() is False
    yield r
    r.tablet.close()
    await r.server.close()
    await r.hub.close()


async def test_the_tablet_is_asked_only_while_an_app_uses_its_camera(rig):
    rig.app("use tablet 1")
    assert await rig.wanted() is True
    await rig.tablet.send(START)
    assert (await rig.tablet.recv_until("camera_state"))["state"] == "showing"
    await rig.send(unit(1, SPS, config=True))
    await rig.send(unit(1, DELTA))  # no keyframe yet: dropped, and one is asked for
    assert (await rig.tablet.recv_until("camera_keyframe_request"))["stream_epoch"] == 1
    await rig.send(unit(1, KEYFRAME, key=True))
    await rig.send(unit(1, DELTA))
    await until(lambda: len(rig.got("unit")) == 2)
    assert [bytes.fromhex(x) for x in rig.got("unit")] == [SPS + KEYFRAME, DELTA]
    assert rig.got("rotate")[-1] == 90
    rig.app("use tablet 0")
    assert await rig.wanted() is False
    await rig.send(unit(1, KEYFRAME, key=True))  # nobody looks
    await rig.tablet.send({"type": "camera_stop", "reason": "user"})
    assert (await rig.tablet.recv_until("camera_state"))["state"] == "stopped"
    assert len(rig.got("unit")) == 2


async def test_a_late_stop_of_the_last_camera_does_not_end_the_next(rig):
    await rig.tablet.send(START)
    assert (await rig.tablet.recv_until("camera_state"))["stream_epoch"] == 1
    await rig.tablet.send(START | {"stream_epoch": 2, "rotation": 270})
    assert (await rig.tablet.recv_until("camera_state"))["stream_epoch"] == 2
    await rig.tablet.send({"type": "camera_stop", "stream_epoch": 1})
    await rig.tablet.send({"type": "camera_stop", "stream_epoch": 2})
    state = await rig.tablet.recv_until("camera_state")
    assert (state["state"], state["stream_epoch"]) == ("stopped", 2)  # nothing about 1
    assert not rig.hub.active


async def test_the_switching_camera_follows_the_window(rig):
    rig.app("use auto 1")
    await until(lambda: rig.got("auto")[-1:] == ["pc"])
    rig.there = True
    assert await rig.wanted() is True
    await until(lambda: rig.got("auto")[-1] == "tablet")
    rig.there = False
    assert await rig.wanted() is False
    await until(lambda: rig.got("auto")[-1] == "pc")


async def test_without_the_tablet_the_switching_camera_shows_the_pcs_own(rig):
    rig.there = True
    rig.app("use auto 1")
    await until(lambda: rig.got("auto")[-1:] == ["tablet"])
    rig.tablet.close()
    await until(lambda: rig.got("auto")[-1] == "pc")
    await rig.connect()
    assert await rig.wanted() is True


async def test_a_pc_without_the_camera_says_so(rig):
    rig.problem = "no camera"
    await rig.tablet.send(START)
    state = await rig.tablet.recv_until("camera_state")
    assert (state["state"], state["detail"]) == ("failed", "no camera")
    assert not rig.hub.active


def test_the_devices_are_found_by_their_names(tmp_path):
    for name, label in (("video0", "HP HD Camera"), ("video10", "Konkatter Camera"),
                        ("video11", "Konkatter Tablet")):  # fmt: skip
        (tmp_path / name).mkdir()
        (tmp_path / name / "name").write_text(label + "\n")
    assert camera.devices(tmp_path) == {"auto": "/dev/video10", "tablet": "/dev/video11"}
    assert camera.own_camera(tmp_path) == "/dev/video0"
    assert camera.devices(tmp_path / "none") == {}
    assert not camera.old_names(tmp_path)


def test_cameras_from_before_the_rename_still_work(tmp_path):
    for name, label in (("video0", "PadBridge Camera"), ("video1", "PadBridge Tablet"),
                        ("video2", "HP HD Camera")):  # fmt: skip
        (tmp_path / name).mkdir()
        (tmp_path / name / "name").write_text(label + "\n")
    assert camera.devices(tmp_path) == {"auto": "/dev/video0", "tablet": "/dev/video1"}
    assert camera.own_camera(tmp_path) == "/dev/video2"
    assert camera.old_names(tmp_path)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux only")
def test_an_app_is_found_by_the_process_that_reads_the_camera(tmp_path):
    for pid, parent in ((70, 1), (80, 70)):
        (tmp_path / str(pid) / "fd").mkdir(parents=True)
        (tmp_path / str(pid) / "stat").write_text(f"{pid} (a b) c) S {parent} 0")
    os.symlink("/dev/video10", tmp_path / "80" / "fd" / "3")
    assert users("/dev/video10", tmp_path) == [80, 70]


@pytest.mark.skipif(sys.platform != "linux", reason="Linux only")
def test_an_app_that_reads_through_pipewire_is_found(tmp_path):
    for pid, name in ((60, "pipewire"), (90, "snapshot")):
        (tmp_path / str(pid) / "fd").mkdir(parents=True)
        (tmp_path / str(pid) / "comm").write_text(name + "\n")
        (tmp_path / str(pid) / "stat").write_text(f"{pid} ({name}) S 1 0")
    os.symlink("/dev/video10", tmp_path / "60" / "fd" / "3")
    source = {"media.class": "Video/Source", "api.v4l2.path": "/dev/video10"}
    other = {"media.class": "Video/Source", "api.v4l2.path": "/dev/video0"}
    objects = [
        {"id": n, "info": {"props": props}}
        for n, props in enumerate([
            source, other, {"client.id": 4}, {"client.id": 5},
            {"application.process.id": 90}, {"application.process.id": 91},
            {"link.output.node": 0, "link.input.node": 2},
            {"link.output.node": 1, "link.input.node": 3},
        ])
    ]  # fmt: skip
    assert users("/dev/video10", tmp_path, lambda: [*objects, {"id": 9, "info": None}]) == [90]


def test_the_setup_copies_the_extension(tmp_path):
    target = install_extension(tmp_path)
    install_extension(tmp_path)  # again, for an update
    assert json.loads((target / "metadata.json").read_text())["uuid"] == target.name
    assert (target / "extension.js").exists()


def test_a_camera_that_was_off_for_long_does_not_start_with_old_pictures():
    """Neither at its first use, long after Konkatter started, nor after a pause."""
    gi = pytest.importorskip("gi")
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst

    Gst.init(None)
    size = camera.WIDTH * camera.HEIGHT * 2
    pipeline = Gst.parse_launch(f"appsrc name=src format=time caps={camera.RAW} ! {camera.END}")
    seen = []
    pipeline.get_by_name("end").set_property("wait-on-eos", False)

    def count(_pad, _info):
        seen.append(1)
        return Gst.PadProbeReturn.OK

    end = pipeline.get_by_name("end").get_static_pad("sink")
    end.add_probe(Gst.PadProbeType.BUFFER, count)
    pipeline.set_state(Gst.State.PLAYING)
    for second in (60, 120, 120.1):  # the first time, and after a pause
        picture = Gst.Buffer.new_wrapped(bytes(size))
        picture.pts = int(second * Gst.SECOND)
        pipeline.get_by_name("src").emit("push-buffer", picture)
    pipeline.get_by_name("src").emit("end-of-stream")
    done = Gst.MessageType.EOS | Gst.MessageType.ERROR
    message = pipeline.get_bus().timed_pop_filtered(20 * Gst.SECOND, done)
    pipeline.set_state(Gst.State.NULL)
    assert message is not None and message.type == Gst.MessageType.EOS
    assert 3 <= len(seen) < 30
