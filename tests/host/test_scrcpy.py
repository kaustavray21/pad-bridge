"""The second screen's client for scrcpy's server (exp-006), against a fake server."""

import asyncio
import struct
import sys
from pathlib import Path

import pytest
from padbridge.second_screen import scrcpy
from padbridge.second_screen.scrcpy import Options, ScrcpySession

FAKE = Path(__file__).with_name("fake_scrcpy.py")


class FakeAdb:
    """Records adb use; 'adb shell … Server' runs the fake server on the forwarded port."""

    def __init__(self, log):
        self.calls, self.log, self.port = [], log, None

    def push(self, local, remote):
        self.calls.append(("push", remote))

    def forward(self, port, remote):
        self.port = port
        self.calls.append(("forward", remote))

    def remove_forward(self, port):
        self.calls.append(("remove_forward", port))

    def command(self, *args):
        server_args = list(args[args.index("com.genymobile.scrcpy.Server") + 2 :])
        self.server_args = server_args
        return [sys.executable, str(FAKE), str(self.port), str(self.log), *server_args]


async def until(predicate, timeout=3.0):
    for _ in range(int(timeout / 0.01)):
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition not reached")


async def test_video_and_control_session(tmp_path):
    adb = FakeAdb(tmp_path / "control.log")
    units, sizes = [], []
    session = ScrcpySession(
        adb, tmp_path / "jar", Options(control=True, new_display="1920x1080/240"),
        on_unit=units.append, on_size=lambda w, h: sizes.append((w, h)),
    )  # fmt: skip
    await session.start()
    try:
        await until(lambda: len(units) == 3)
        assert sizes == [(64, 48)] and session.size == (64, 48)
        assert session.device_name == "FakePad"
        assert [(u.config_only, u.keyframe, u.data[-3:]) for u in units] == [
            (True, False, b"SPS"), (False, True, b"KEY"), (False, False, b"LTA"),
        ]  # fmt: skip
        assert {u.stream_epoch for u in units} == {1} and units[0].pts_us == 1000
        await until(lambda: session.display_id == 7)
        assert "new_display=1920x1080/240" in adb.server_args
        assert adb.calls[0] == ("push", session.remote_jar)
        await session.send(scrcpy.encode_reset_video())
        await until(lambda: (tmp_path / "control.log").exists()
                    and "11" in (tmp_path / "control.log").read_text())  # fmt: skip
    finally:
        await session.stop()
    assert adb.calls[-1][0] == "remove_forward"


async def test_audio_only_session(tmp_path):
    adb = FakeAdb(tmp_path / "control.log")
    pcm = []
    session = ScrcpySession(
        adb, tmp_path / "jar", Options(video=False, audio=True), on_pcm=pcm.append
    )
    await session.start()
    try:
        await until(lambda: len(pcm) == 2)
        assert pcm[0] == b"\1\0" * 2048
        assert "audio_codec=raw" in adb.server_args and "audio_source=output" in adb.server_args
    finally:
        await session.stop()


async def test_end_is_reported_once(tmp_path):
    adb = FakeAdb(tmp_path / "control.log")
    ended = []
    session = ScrcpySession(adb, tmp_path / "jar", Options(video=False, audio=True),
                            on_end=ended.append)  # fmt: skip
    await session.start()
    assert session._proc is not None
    session._proc.kill()  # the tablet side goes away
    await until(lambda: ended == ["the tablet ended it"])
    await session.stop()
    assert ended == ["the tablet ended it"]


def test_mouse_and_key_encodings_match_the_server():
    # Field layouts from scrcpy v5.0.1 ControlMessageReader.
    msg = scrcpy.encode_touch(7, 10, 20, 1920, 1072, pressure=0)
    assert len(msg) == 32 and msg[0] == 2 and msg[1] == 7
    assert struct.unpack(">q", msg[2:10]) == (-1,)
    assert struct.unpack(">iiHHH", msg[10:24]) == (10, 20, 1920, 1072, 0)
    assert scrcpy.encode_touch(0, 0, 0, 1, 1)[22:24] == b"\xff\xff"  # full pressure
    scroll = scrcpy.encode_scroll(5, 6, 100, 100, 0, -1)
    assert len(scroll) == 21 and struct.unpack(">hh", scroll[13:17]) == (0, -2048)
    assert scrcpy.encode_keycode(1, 66, meta=0x1000) == struct.pack(">BBiii", 0, 1, 66, 0, 0x1000)
    assert scrcpy.encode_text("হ্যালো") == struct.pack(">BI", 1, 18) + "হ্যালো".encode()
    assert scrcpy.encode_start_app("com.google.android.youtube")[:2] == bytes([16, 26])


def test_long_text_is_cut_on_a_character_boundary():
    msg = scrcpy.encode_text("আ" * 200)  # 3 bytes each
    (length,) = struct.unpack(">I", msg[1:5])
    assert length == 300 and msg[5:].decode() == "আ" * 100


@pytest.mark.parametrize(("options", "present", "absent"), [
    (Options(), ["video=true", "audio=false", "control=false", "max_fps=30"], ["new_display"]),
    (Options(video=False, audio=True), ["audio_codec=raw"], ["max_fps=30"]),
])  # fmt: skip
def test_server_arguments(options, present, absent):
    args = options.args(0x1A2B3C4D)
    assert args[0] == "scid=1a2b3c4d" and "tunnel_forward=true" in args
    assert all(p in args for p in present)
    assert not any(a.startswith(tuple(absent)) for a in args)
