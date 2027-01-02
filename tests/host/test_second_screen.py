"""Second screen and tablet sound (PROTOCOL.md §7.8, §7.9), with fake scrcpy sessions."""

import asyncio
import struct
import sys
from pathlib import Path

import pytest
from padbridge.display.outputs import Output
from padbridge.mirror.relay import MirrorRelay
from padbridge.protocol.handshake import ClientHandshake
from padbridge.protocol.video import AccessUnit
from padbridge.second_screen import scrcpy
from padbridge.second_screen.input import InputMapper
from padbridge.second_screen.session import SecondScreen, TabletSound, display_spec
from padbridge.transport.adb import AdbError
from padbridge.transport.adb_wifi import TURN_ON
from padbridge.transport.server import HostServer

from tests.host.test_audio_outputs import FakeSound
from tests.host.test_transport import KEY, KEYS, FakeTablet, until

FAKE_VIEWER = Path(__file__).with_name("fake_viewer.py")
TV = Output("HDMI-1", "TCL TV", 1920, 1080, 60.0, False, "RDA8503")
SPS, KEYFRAME = b"\0\0\0\1\x67S", b"\0\0\0\1\x65K"


@pytest.mark.parametrize(
    ("output", "quality", "size", "expected"),
    [
        (TV, "balanced", "compact", ("1920x1080/160", 30, 8_000_000)),
        (TV, "smooth", "compact", ("1920x1080/160", 60, 12_000_000)),
        (TV, "balanced", "comfortable", ("1920x1080/200", 30, 8_000_000)),
        (TV, "balanced", "large", ("1920x1080/240", 30, 8_000_000)),
        (
            Output("HDMI-1", "4K", 3840, 2160, 30.0, False),
            "sharp",
            "compact",
            ("3840x2160/320", 30, 16_000_000),
        ),
        (
            Output("HDMI-1", "4K", 3840, 2160, 30.0, False),
            "balanced",
            "compact",
            ("1920x1080/160", 30, 8_000_000),
        ),
        (
            Output("eDP-1", "Laptop", 1366, 768, 60.0, True),
            "balanced",
            "compact",
            ("1366x768/120", 30, 8_000_000),
        ),
    ],
)
def test_display_spec(output, quality, size, expected):
    assert display_spec(output, quality, size) == expected


def touch(msg):
    action, _pid, x, y, _w, _h, pressure, action_button, buttons = struct.unpack(
        ">BqiiHHHii", msg[1:]
    )
    return action, x, y, pressure, action_button, buttons


def test_mouse_hover_click_and_buttons():
    m = InputMapper(1920, 1080)
    assert touch(m.handle({"t": "move", "x": 0.5, "y": 0.5})[0]) == (7, 960, 540, 0, 0, 0)
    assert touch(m.handle({"t": "button", "b": 1, "down": True, "x": 0.5, "y": 0.5})[0])[0] == 0
    assert touch(m.handle({"t": "move", "x": 1, "y": 1})[0])[:3] == (2, 1919, 1079)  # drag
    up = touch(m.handle({"t": "button", "b": 1, "down": False})[0])
    assert up[0] == 1 and up[4] == 1 and up[5] == 0
    right = touch(m.handle({"t": "button", "b": 3, "down": True})[0])
    assert right[4] == 2 and right[5] == 2  # BUTTON_SECONDARY: context menus
    m.handle({"t": "button", "b": 3, "down": False})
    assert m.handle({"t": "button", "b": 8, "down": True}) == [scrcpy.encode_keycode(0, 4)]
    assert m.handle({"t": "button", "b": 1, "down": False}) == []  # not pressed: nothing


def test_scroll_direction():
    (msg,) = InputMapper(100, 100).handle({"t": "scroll", "dx": 0, "dy": 1})
    assert struct.unpack(">hh", msg[13:17]) == (0, -2048)  # down on the PC: down on Android


def test_keys_become_text_or_key_codes():
    m = InputMapper(100, 100)
    assert m.handle({"t": "key", "down": True, "name": "a", "text": "a"}) == [
        scrcpy.encode_text("a")
    ]
    assert m.handle({"t": "key", "down": False, "name": "a", "text": "a"}) == []
    assert m.handle({"t": "key", "down": True, "name": "c", "text": "c", "ctrl": True}) == [
        scrcpy.encode_keycode(0, 31, 0x3000)
    ]
    assert m.handle({"t": "key", "down": True, "name": "Return", "text": ""}) == [
        scrcpy.encode_keycode(0, 66)
    ]
    assert m.handle({"t": "key", "down": True, "name": "অ", "text": "অ"}) == [
        scrcpy.encode_text("অ")
    ]
    assert m.handle({"t": "key", "down": True, "name": "Hyper_L", "text": ""}) == []


class FakeSession:
    instances: list["FakeSession"] = []  # noqa: RUF012 - shared on purpose

    def __init__(self, adb, jar, options, on_unit=None, on_size=None, on_pcm=None, on_end=None):
        self.options, self.sent, self.epoch, self.stopped = options, [], 0, False
        self.on_unit, self.on_size, self.on_pcm, self.on_end = on_unit, on_size, on_pcm, on_end
        FakeSession.instances.append(self)

    async def start(self):
        self.epoch = 1
        if self.options.video:
            self.on_size(1920, 1080)
            self.on_unit(AccessUnit(1, 1, SPS, config_only=True))
            self.on_unit(AccessUnit(1, 2, KEYFRAME, keyframe=True))
        if self.options.audio:
            asyncio.get_running_loop().call_later(0.2, self.on_pcm, b"\1\0" * 2048)

    async def send(self, message):
        self.sent.append(message)

    async def stop(self):
        self.stopped = True


async def cable():
    return object()


@pytest.fixture
def harness(tmp_path):
    FakeSession.instances.clear()
    out = tmp_path / "units.jsonl"
    cmd = [sys.executable, str(FAKE_VIEWER)]
    relay = MirrorRelay(command=lambda d, dec, interactive=False: [*cmd, d, dec, str(out), "input"])
    record = tmp_path / "played.pcm"
    script = f"import sys; open({str(record)!r}, 'wb').write(sys.stdin.buffer.read(4096))"

    def player(_sink):
        return [sys.executable, "-c", script]

    second = SecondScreen(relay, cable, lambda: tmp_path, session_factory=FakeSession)
    sound = TabletSound(cable, lambda: tmp_path, session_factory=FakeSession, player=player)
    server = HostServer(KEYS.get, port=0, heartbeat_ms=2000, mirror=relay, sound=FakeSound(),
                        second_screen=second, tablet_sound=sound)  # fmt: skip
    return server, out, record


async def connect(server):
    tablet = FakeTablet(server.port)
    await tablet.open()
    caps = [
        "video.h264",
        "video.mirror",
        "audio.outputs",
        "display.second_screen",
        "audio.tablet_capture",
    ]
    hs = ClientHandshake(
        "pad-01", KEY, capabilities=caps, app_version="t", model="t", android_sdk=34
    )
    await tablet.send(hs.receive_challenge(await tablet.recv()))
    return tablet, hs.receive_welcome(await tablet.recv())


async def test_second_screen_shows_on_the_tv_and_takes_the_pcs_mouse(harness):
    server, out, _ = harness
    await server.start()
    await server.set_displays([TV])
    try:
        tablet, session = await connect(server)
        assert {"display.second_screen", "audio.tablet_capture"} <= session.capabilities
        await tablet.send(
            {"type": "second_screen_start", "display": "HDMI-1", "quality": "balanced"}
        )
        assert (await tablet.recv_until("second_screen_state"))["state"] == "starting"
        assert (await tablet.recv_until("second_screen_state"))["state"] == "showing"
        assert server.mirroring  # the PC's virtual monitor goes away meanwhile
        (fake,) = FakeSession.instances
        assert fake.options.new_display == "1920x1080/160" and fake.options.control
        assert "display_ime_policy=hide" in fake.options.args(1)
        await until(lambda: out.exists() and SPS.hex() + KEYFRAME.hex() in out.read_text())
        await until(lambda: any(m[0] == 2 for m in fake.sent))  # the viewer's click arrived
        click = next(m for m in fake.sent if m[0] == 2)
        assert touch(click)[:3] == (0, 960, 540)
        await tablet.send({"type": "second_screen_app", "package": "com.google.android.youtube"})
        await until(lambda: scrcpy.encode_start_app("com.google.android.youtube") in fake.sent)
        await tablet.send({"type": "second_screen_app", "package": "x; reboot"})
        assert (await tablet.recv_until("error"))["code"] == "invalid_message"
        for key, code in (("back", 4), ("forward", 125)):
            await tablet.send({"type": "second_screen_key", "key": key})
            await until(lambda code=code: scrcpy.encode_keycode(1, code) in fake.sent)
        await tablet.send({"type": "second_screen_key", "key": "power"})
        assert (await tablet.recv_until("error"))["code"] == "invalid_message"
        await tablet.send({"type": "second_screen_stop"})
        assert (await tablet.recv_until("second_screen_state"))["state"] == "stopped"
        assert fake.stopped and not server.mirroring
        tablet.close()
    finally:
        await server.close()


START = {"type": "second_screen_start", "display": "HDMI-1", "quality": "balanced"}


async def test_a_slow_start_is_not_taken_for_a_silent_tablet(harness, monkeypatch):
    server, _, _ = harness
    server.heartbeat_ms = 100  # silent after 0.5 s
    start = FakeSession.start

    async def slowly(self):
        await asyncio.sleep(1.2)
        await start(self)

    monkeypatch.setattr(FakeSession, "start", slowly)
    await server.start()
    await server.set_displays([TV])
    try:
        tablet, _ = await connect(server)

        async def alive():
            while True:
                await tablet.send({"type": "ping", "t_us": 0})
                await asyncio.sleep(0.03)

        pings = asyncio.create_task(alive())
        await tablet.send(START)
        await tablet.send(START)  # tapped twice: still one second screen
        await until(lambda: server.mirror.state == "showing")
        assert server.sessions_started == 1 and not server.active.closed.is_set()
        await tablet.send({"type": "second_screen_stop"})
        await until(lambda: not server.mirroring)
        assert len(FakeSession.instances) == 1
        pings.cancel()
        tablet.close()
    finally:
        await server.close()


async def test_the_second_screen_ends_with_the_connection_that_started_it(harness, monkeypatch):
    server, _, _ = harness
    started = asyncio.Event()
    go = asyncio.Event()
    start = FakeSession.start

    async def waiting(self):
        started.set()
        await go.wait()
        await start(self)

    monkeypatch.setattr(FakeSession, "start", waiting)
    await server.start()
    await server.set_displays([TV])
    try:
        first, _ = await connect(server)
        await first.send(START)
        await started.wait()
        second, _ = await connect(server)  # the tablet came back while it was starting
        go.set()
        await until(lambda: FakeSession.instances[0].stopped)
        await until(lambda: not server.mirroring)
        first.close()
        second.close()
    finally:
        await server.close()


async def test_unknown_display_fails(harness):
    server, _, _ = harness
    await server.start()
    try:
        tablet, _ = await connect(server)
        await tablet.send({"type": "second_screen_start", "display": "HDMI-9"})
        state = await tablet.recv_until("second_screen_state")
        assert state["state"] == "failed" and FakeSession.instances == []
        tablet.close()
    finally:
        await server.close()


async def test_tablet_sound_plays_on_a_pc_output_and_comes_back(harness):
    server, _, record = harness
    await server.start()
    try:
        tablet, _ = await connect(server)
        hdmi = "alsa_output.pci.HiFi__HDMI1__sink"
        await tablet.recv_until("audio_outputs")
        await tablet.send({"type": "tablet_audio", "output": "padbridge_speakers"})  # would loop
        assert (await tablet.recv_until("error"))["code"] == "invalid_message"
        await tablet.send({"type": "tablet_audio", "output": hdmi})
        state = await tablet.recv_until("tablet_audio_state")
        assert state == {"type": "tablet_audio_state", "output": hdmi, "state": "playing"}
        # One choice: the HDMI output is now also the PC's default, as GNOME shows it.
        assert server.sound.default == hdmi
        (fake,) = FakeSession.instances
        assert fake.options.audio and not fake.options.video
        await until(lambda: record.exists() and record.read_bytes() == b"\1\0" * 2048)
        # Choosing the tablet's own sink in GNOME would loop: the sound returns to the tablet.
        await server.set_sound_outputs(server.sound.outputs, "padbridge_speakers")
        state = await tablet.recv_until("tablet_audio_state")
        assert state["state"] == "tablet" and fake.stopped
        tablet.close()
    finally:
        await server.close()


async def test_both_modes_say_what_is_wrong_when_adb_cannot_be_opened(harness, tmp_path):
    server, _, _ = harness

    async def off():
        raise AdbError(TURN_ON)

    server.second_screen._adb = server.tablet_sound._adb = off
    await server.start()
    await server.set_displays([TV])
    try:
        tablet, _ = await connect(server)
        await tablet.send({"type": "second_screen_start", "display": "HDMI-1"})
        state = await tablet.recv_until("second_screen_state")
        assert (state["state"], state["detail"]) == ("failed", TURN_ON)
        await server.tablet_sound.choose("speakers")
        assert (server.tablet_sound.state, server.tablet_sound.detail) == ("failed", TURN_ON)
    finally:
        await server.close()
