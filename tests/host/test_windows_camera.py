"""Konkatter's cameras on Windows: the pipe, the DLL, its setup, and the search for the app."""

import contextlib
import ctypes
import sys
import time
from ctypes import wintypes
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from padbridge.windows import camera, camera_setup, camera_users

PICTURE = camera.PICTURE
SOURCE = Path(__file__).parents[2] / "packaging/windows/camera/camera.cpp"


def until(check, seconds=5.0):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "it did not happen"
        time.sleep(0.01)


def reader(name):
    """Like the DLL, it tries again while the pipe is taken by the reader before it."""
    opened = []

    def attempt():
        with contextlib.suppress(OSError):
            opened.append(open(name, "rb", buffering=0))  # noqa: SIM115
        return opened

    until(attempt)
    return opened[0]


def whole(pipe):
    got = b""
    while len(got) < PICTURE:
        got += pipe.read(PICTURE - len(got))
    return got


def solid(value):
    return bytes([value]) * PICTURE


def test_a_camera_without_new_pictures_turns_black(monkeypatch):
    monkeypatch.setattr(camera, "REPEAT", 0.01)
    now = [0.0]
    slot = camera.Slot(lambda used: None, clock=lambda: now[0])
    assert slot.next(-1)[1] == camera.BLACK
    slot.put(solid(90))
    number, picture = slot.next(0)
    assert picture == solid(90)
    now[0] = 0.5
    assert slot.next(number) == (number, solid(90))  # the same again
    now[0] = 2.0
    assert slot.next(number) == (number, camera.BLACK)


def test_the_first_app_and_the_last_one_are_reported():
    said = []
    slot = camera.Slot(said.append)
    for by in (1, 1, -1, -1):
        slot.look(by)
    assert said == [True, False]


@pytest.fixture
def served():
    """A camera's pipe, under a name of its own."""
    said = []
    slot = camera.Slot(said.append)
    name = rf"\\.\pipe\PadBridge.Test.{time.monotonic_ns()}"
    camera.PipeServer(name, slot).start()
    return name, slot, said


def test_every_reader_of_the_pipe_gets_the_newest_picture(served):
    name, slot, said = served
    slot.put(solid(7))
    with reader(name) as one, reader(name) as two:
        until(lambda: slot.users == 2)
        assert whole(one) == whole(two) == solid(7)
    until(lambda: slot.users == 0)
    assert said == [True, False]


def test_another_program_cannot_take_the_name_of_the_pipe(served):
    with pytest.raises(OSError):
        camera.PipeServer(served[0], served[1]).start()


def test_the_pcs_own_camera_is_not_one_that_a_program_made():
    assert camera.is_own("USB2.0 HD UVC WebCam")
    assert not camera.is_own("Konkatter Camera (Windows Virtual Camera)")
    assert not camera.is_own("OBS Virtual Camera")


PARENTS = {
    10: (1, "explorer.exe"), 20: (10, "chrome.exe"), 21: (20, "chrome.exe"),
    30: (10, "ms-teams.exe"), 31: (30, "msedgewebview2.exe"), 32: (31, "msedgewebview2.exe"),
    40: (41, "odd.exe"), 41: (40, "odd.exe"),
}  # fmt: skip


@pytest.mark.parametrize(
    ("users", "expected"),
    [
        ([21], 200),  # a helper of the browser
        ([32], 300),  # two steps up
        ([21, 32], 300),  # the one used last
        ([40], None),  # parents in a circle: numbers are used again
        ([99], None),
        ([], None),
    ],
)
def test_the_window_of_the_app_is_found_through_its_parents(users, expected):
    windows = [(100, 10), (300, 30), (200, 20), (201, 20)]
    assert camera_users.window_of(users, PARENTS, windows) == expected


def test_this_process_and_its_parent_are_listed():
    import os

    assert camera_users.processes()[os.getpid()][0] == os.getppid()
    assert isinstance(camera_users.windows(), list)


def test_users_are_only_those_of_the_switching_camera(monkeypatch):
    def listen(heard):
        heard({"Konkatter Tablet (Windows Virtual Camera)": {1}, "WebCam": {2},
               "Konkatter Camera (Windows Virtual Camera)": {3}})  # fmt: skip
        return object()

    monkeypatch.setattr(camera_users, "_listen", listen)
    assert camera_users.CameraUsers("Konkatter Camera")() == {3}


def test_without_windows_reports_there_is_no_answer(monkeypatch):
    def refuse(heard):
        raise OSError("no")

    monkeypatch.setattr(camera_users, "_listen", refuse)
    users = camera_users.CameraUsers("Konkatter Camera")
    assert users() == users() == set()


def test_a_new_version_of_the_dll_gets_another_name(tmp_path, monkeypatch):
    dll = tmp_path / "PadBridgeCamera.dll"
    assert camera_setup.up_to_date(dll)  # nothing to install
    dll.write_bytes(b"one")
    first = camera_setup.name_of(dll)
    monkeypatch.setattr(camera_setup, "registered", lambda kind: tmp_path / first)
    assert camera_setup.up_to_date(dll) and not camera_setup.installed()
    (tmp_path / first).write_bytes(b"one")
    assert camera_setup.installed()
    dll.write_bytes(b"two")
    assert not camera_setup.up_to_date(dll)


def test_why_there_is_no_camera(monkeypatch):
    monkeypatch.setattr(camera_setup, "installed", lambda: False)
    monkeypatch.setattr(camera_setup, "supported", lambda: True)
    assert camera_setup.problem() == camera_setup.MISSING
    monkeypatch.setattr(camera_setup, "supported", lambda: False)
    assert camera_setup.problem() == camera_setup.TOO_OLD


def test_the_dll_and_python_agree():
    text = SOURCE.read_text()
    first = camera_setup.CLASSES["auto"].strip("{}").split("-")[0].lower()
    assert text.count(f"0x{first}") == 2
    for kind, name in camera.PIPES.items():
        assert name.replace("\\", "\\\\") in text, kind
    assert f"WIDTH = {camera.WIDTH}, HEIGHT = {camera.HEIGHT}" in text


@pytest.mark.skipif(not camera_setup.DLL.exists(), reason="the DLL is not built")
def test_the_dll_gives_the_pictures_of_the_pipe_to_an_app(monkeypatch):
    """As Windows' camera service does it, but in this process."""
    from comtypes import GUID

    try:
        dll = ctypes.WinDLL(str(camera_setup.DLL))
    except OSError:
        pytest.skip("this Windows has no media parts")
    slot = camera.Slot(lambda used: None)
    server = camera.PipeServer(camera.PIPES["tablet"], slot)
    try:
        server.start()
    except OSError:
        pytest.skip("Konkatter runs and has the pipe")
    camera.start_media()
    slot.put(solid(77))
    pointer = ctypes.c_void_p

    def get(item, place, *args, types=()):
        out = pointer()
        code = camera._method(item, place, *types, ctypes.POINTER(pointer))(*args, out)
        assert code == 0, hex(code & 0xFFFFFFFF)
        return out

    def guid(text):
        return ctypes.byref(GUID(text))

    factory, clsid = pointer(), guid(camera_setup.CLASSES["tablet"])
    factory_id = guid("{00000001-0000-0000-C000-000000000046}")
    assert dll.DllGetClassObject(clsid, factory_id, ctypes.byref(factory)) == 0
    any_id = ctypes.c_void_p
    activate = get(factory, 3, None, guid("{7FEE9E9A-4A89-47A6-899C-B6A53A70FB67}"),
                   types=(pointer, any_id))  # fmt: skip
    source = get(activate, 33, guid("{279A808D-AEC7-40C8-9C6B-A6B492C78A66}"), types=(any_id,))
    reader = pointer()
    create = ctypes.WinDLL("mfreadwrite").MFCreateSourceReaderFromMediaSource
    assert create(source, None, ctypes.byref(reader)) == 0
    assert camera._method(reader, 4, wintypes.DWORD, wintypes.BOOL)(0, True) == 0  # the stream
    index, flags, at, sample = wintypes.DWORD(), wintypes.DWORD(), ctypes.c_int64(), pointer()
    read = camera._method(reader, 9, wintypes.DWORD, wintypes.DWORD, *[pointer] * 4)

    def picture():
        """The next picture's first and last byte."""
        for _ in range(20):
            sample.value = None
            assert read(0, 0, *(ctypes.addressof(x) for x in (index, flags, at, sample))) == 0
            if sample.value:
                break
        buffer = get(sample, 41)  # ConvertToContiguousBuffer
        data, size = pointer(), wintypes.DWORD()
        lock = camera._method(buffer, 3, pointer, pointer, pointer)
        assert lock(ctypes.addressof(data), None, ctypes.addressof(size)) == 0
        found = ctypes.string_at(data, size.value)
        camera._method(buffer, 4)()
        camera._method(buffer, 2)()
        camera._method(sample, 2)()
        assert len(found) == PICTURE
        return found[0], found[-1]

    seen = []

    def shows(value):
        seen.append(picture())
        return seen[-1] == (value, value)

    until(lambda: slot.put(solid(77)) or shows(77))
    assert slot.users == 1
    until(lambda: slot.put(solid(200)) or shows(200))
    camera._method(source, 12)()  # Shutdown
    for item in (reader, source, activate, factory):
        camera._method(item, 2)()
    until(lambda: slot.users == 0)
