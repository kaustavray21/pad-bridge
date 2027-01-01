"""The tablet's camera as a camera of the PC (PROTOCOL.md §7.10)."""

import json
import sys

import pytest
from padbridge import camera
from padbridge.mirror.relay import MirrorRelay
from padbridge.protocol.framing import Channel, encode_frame
from padbridge.protocol.handshake import ClientHandshake
from padbridge.protocol.video import chunk_access_unit
from padbridge.transport.server import HostServer

from tests.host.test_mirror import DELTA, FAKE_VIEWER, KEYFRAME, SPS, unit
from tests.host.test_transport import KEY, KEYS, FakeTablet, until

START = {"type": "camera_start", "stream_epoch": 1, "codec": "h264", "width": 64, "height": 64,
         "fps": 30, "rotation": 90}  # fmt: skip


@pytest.fixture
async def rig(tmp_path):
    out, problems = tmp_path / "units.jsonl", []
    relay = MirrorRelay(
        command=lambda d, dec, interactive=False: [
            sys.executable, str(FAKE_VIEWER), d, dec, str(out), "ok",
        ],
        channel=Channel.CAMERA,
    )  # fmt: skip
    server = HostServer(KEYS.get, port=0, heartbeat_ms=2000, camera=relay,
                        camera_problem=lambda: problems[0] if problems else None)  # fmt: skip
    await server.start()
    tablet = FakeTablet(server.port)
    await tablet.open()
    hs = ClientHandshake("pad-01", KEY, capabilities=["video.h264", "video.camera"],
                         app_version="t", model="t", android_sdk=34)  # fmt: skip
    await tablet.send(hs.receive_challenge(await tablet.recv()))
    assert "video.camera" in hs.receive_welcome(await tablet.recv()).capabilities

    async def send(au):
        for frame in chunk_access_unit(au, channel=Channel.CAMERA):
            await tablet.send_raw(encode_frame(frame))

    yield tablet, send, out, problems, relay
    tablet.close()
    await server.close()
    await relay.stop(None)


async def test_the_camera_reaches_the_pc_and_stops(rig):
    tablet, send, out, _, relay = rig
    await tablet.send(START)
    assert (await tablet.recv_until("camera_state"))["state"] == "starting"
    await send(unit(1, SPS, config=True))
    await send(unit(1, KEYFRAME, key=True))
    await send(unit(1, DELTA))
    assert await tablet.recv_until("camera_state") == {"type": "camera_state", "state": "showing"}
    await until(lambda: out.exists() and len(out.read_text().splitlines()) == 2)
    first = json.loads(out.read_text().splitlines()[0])
    assert bytes.fromhex(first["hex"]) == SPS + KEYFRAME
    assert relay.display == "90"
    await tablet.send({"type": "camera_stop", "reason": "user"})
    assert (await tablet.recv_until("camera_state"))["state"] == "stopped"
    assert not relay.active


async def test_a_lost_tablet_turns_the_camera_off(rig):
    tablet, _, _, _, relay = rig
    await tablet.send(START)
    await tablet.recv_until("camera_state")
    tablet.close()
    await until(lambda: not relay.active)


async def test_a_pc_without_the_camera_says_so(rig):
    tablet, _, _, problems, relay = rig
    problems.append("no camera")
    await tablet.send(START)
    state = await tablet.recv_until("camera_state")
    assert (state["state"], state["detail"]) == ("failed", "no camera")
    assert not relay.active


def test_the_device_is_found_by_its_name(tmp_path):
    for name, label in (("video0", "HP HD Camera"), ("video10", camera.NAME)):
        (tmp_path / name).mkdir()
        (tmp_path / name / "name").write_text(label + "\n")
    assert camera.device(tmp_path) == "/dev/video10"
    assert camera.device(tmp_path / "none") is None
