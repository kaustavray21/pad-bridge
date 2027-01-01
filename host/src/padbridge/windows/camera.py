"""PadBridge's cameras on Windows 11: ``padbridge camera``.

Windows' camera service loads PadBridge's DLL (packaging/windows/camera) for an app that uses one
of the cameras. The DLL takes the pictures from a pipe of this process, and holds it open exactly
while the app looks. The cameras are there as long as this process is. Its stdin and stdout are
those of the Linux side, in padbridge.camera.
"""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
import queue
import sys
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from typing import Any

from padbridge import camera
from padbridge.camera import CONTROL, FLIPS, HEADER, HEIGHT, NAMES, WIDTH, shown
from padbridge.windows.camera_setup import CLASSES

PIPES = {kind: rf"\\.\pipe\PadBridge.Camera.{kind}" for kind in NAMES}
# Only this user's programs and the camera service, which runs as LOCAL SERVICE and as SYSTEM.
WHO = "D:P(A;;GA;;;OW)(A;;GR;;;LS)(A;;GR;;;SY)"
PICTURE = WIDTH * HEIGHT * 3 // 2
BLACK = bytes([16]) * (WIDTH * HEIGHT) + bytes([128]) * (WIDTH * HEIGHT // 2)
STALE = 0.9  # seconds without a picture until the camera is black
REPEAT = 0.25  # also how soon PadBridge notices that an app has stopped looking
OWN_AGAIN = 5.0
RAW = camera.RAW.replace("YUY2", "NV12")

OUTBOUND, FIRST_INSTANCE, NO_REMOTE, MANY = 0x2, 0x80000, 0x8, 255
PIPE_CONNECTED, INVALID = 535, wintypes.HANDLE(-1).value
MF_VERSION, MULTITHREADED = 0x20070, 0
START, SHUTDOWN = 36, 43  # places in IMFVirtualCamera's table


class CameraError(RuntimeError):
    pass


class Slot:
    """What one camera shows: the newest picture, for all apps that look."""

    def __init__(self, report: Callable[[bool], None], clock: Callable[[], float] = time.monotonic):
        self._report, self._clock = report, clock
        self._changed = threading.Condition()
        self._picture, self._at, self._number = BLACK, float("-inf"), 0
        self.users = 0

    def put(self, picture: bytes) -> None:
        with self._changed:
            self._picture, self._at = picture, self._clock()
            self._number += 1
            self._changed.notify_all()

    def next(self, after: int) -> tuple[int, bytes]:
        """The picture after that one; the same again, or black, when none comes."""
        with self._changed:
            self._changed.wait_for(lambda: self._number != after, REPEAT)
            fresh = self._clock() - self._at < STALE
            return self._number, self._picture if fresh else BLACK

    def look(self, by: int) -> None:
        with self._changed:
            before, self.users = self.users, self.users + by
            if (before > 0) != (self.users > 0):
                self._report(self.users > 0)


class _Security(ctypes.Structure):  # SECURITY_ATTRIBUTES
    _fields_ = (
        ("size", wintypes.DWORD), ("descriptor", ctypes.c_void_p), ("inherit", wintypes.BOOL),
    )  # fmt: skip


class PipeServer:
    """Gives every reader of the pipe the pictures of the slot."""

    def __init__(self, name: str, slot: Slot, who: str = WHO) -> None:
        self.name, self.slot = name, slot
        self._kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel.CreateNamedPipeW.restype = wintypes.HANDLE
        advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        self._security = _Security(size=ctypes.sizeof(_Security))
        if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            who, 1, ctypes.byref(self._security, _Security.descriptor.offset), None
        ):
            raise ctypes.WinError(ctypes.get_last_error())

    def start(self) -> None:
        self._listen(self._create(FIRST_INSTANCE))  # so that no other program can be in between

    def _listen(self, pipe: int) -> None:
        threading.Thread(target=self._serve, args=(pipe,), daemon=True).start()

    def _create(self, flags: int = 0) -> int:
        pipe = self._kernel.CreateNamedPipeW(
            self.name, OUTBOUND | flags, NO_REMOTE, MANY, PICTURE, 0, 0,
            ctypes.byref(self._security),
        )  # fmt: skip
        if pipe == INVALID:
            raise ctypes.WinError(ctypes.get_last_error())
        return pipe

    def _serve(self, pipe: int) -> None:
        handle = wintypes.HANDLE(pipe)
        joined = self._kernel.ConnectNamedPipe(handle, None)
        joined = joined or ctypes.get_last_error() == PIPE_CONNECTED
        self._listen(self._create())
        if joined:
            self.slot.look(1)
            try:
                self._send(handle)
            finally:
                self.slot.look(-1)
        self._kernel.CloseHandle(handle)

    def _send(self, handle: wintypes.HANDLE) -> None:
        number, written = -1, wintypes.DWORD()
        while True:
            number, picture = self.slot.next(number)
            if not self._kernel.WriteFile(
                handle, picture, PICTURE, ctypes.byref(written), None
            ):  # the reader is gone
                return


class _Guid(ctypes.Structure):
    _fields_ = (("bytes", ctypes.c_ubyte * 16),)


def _check(result: int, what: str) -> None:
    if result < 0:
        detail = ctypes.FormatError(result).strip()
        raise CameraError(f"{what}: {detail} ({result & 0xFFFFFFFF:#010x})")


def _method(item: ctypes.c_void_p, place: int, *types: Any) -> Callable[..., int]:
    table = ctypes.cast(item, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)
    return lambda *args: prototype(table[place])(item, *args)


def offer(kind: str) -> Callable[[], None]:
    """Adds the camera to Windows, for this user. Returns how to take it away."""
    try:
        create = ctypes.WinDLL("mfsensorgroup").MFCreateVirtualCamera
    except (OSError, AttributeError):
        raise CameraError("This needs Windows 11.") from None
    made = ctypes.c_void_p()
    software, session, this_user = 0, 0, 0
    _check(create(
        software, session, this_user, ctypes.c_wchar_p(NAMES[kind]),
        ctypes.c_wchar_p(CLASSES[kind]), None, 0, ctypes.byref(made),
    ), "Windows did not make the camera")  # fmt: skip
    _check(_method(made, START, ctypes.c_void_p)(None), "Windows did not start the camera")

    def end() -> None:
        _method(made, SHUTDOWN)()
        _method(made, 2)()  # Release

    return end


def start_media() -> None:
    ctypes.WinDLL("ole32").CoInitializeEx(None, MULTITHREADED)
    _check(ctypes.WinDLL("mfplat").MFStartup(MF_VERSION, 0), "Windows' media parts are missing")


def is_own(name: str) -> bool:
    """A camera of this PC, and not one that a program made, such as PadBridge's."""
    return not name.startswith(tuple(NAMES.values())) and "virtual camera" not in name.lower()


def run() -> int:  # pragma: no cover - needs the cameras
    import gi

    gi.require_version("Gst", "1.0")
    gi.require_version("GstApp", "1.0")
    from gi.repository import Gst

    from padbridge.mirror.viewer import _read_exact

    lines = threading.Lock()

    def emit(line: str) -> None:
        with lines:
            print(line, flush=True)

    orders: queue.Queue[tuple[str, Any]] = queue.Queue()

    def reporter(kind: str) -> Callable[[bool], None]:
        def report(used: bool) -> None:
            emit(f"use {kind} {int(used)}")
            orders.put(("settle", None))

        return report

    slots = {kind: Slot(reporter(kind)) for kind in NAMES}
    wanted = ["none"]
    ends: list[Callable[[], None]] = []
    try:
        start_media()
        for kind, slot in slots.items():
            PipeServer(PIPES[kind], slot).start()
            ends.append(offer(kind))
    except (CameraError, OSError) as exc:
        emit(f"error {exc}")
        for end in ends:
            end()
        return 1
    Gst.init(None)
    end_part = camera.END.replace(camera.RAW, RAW)

    def pictures(name: str, pipeline: Any) -> None:
        """The pictures of a pipeline go to the cameras that show it."""
        seen = [False]

        def sample(sink: Any) -> Any:
            buffer = sink.emit("pull-sample").get_buffer()
            if name == "tablet" and not seen[0]:
                seen[0] = True
                emit("showing")
            to = [s for kind, s in slots.items() if s.users and shown(kind, wanted[0]) == name]
            if to:
                data = buffer.extract_dup(0, buffer.get_size())
                for slot in to if len(data) == PICTURE else ():
                    slot.put(data)
            return Gst.FlowReturn.OK

        sink = pipeline.get_by_name("end")
        sink.set_property("emit-signals", True)
        sink.connect("new-sample", sample)

    def tablet_pipeline() -> Any:
        made = Gst.parse_launch(camera.TABLET.replace(camera.RAW, RAW))
        pictures("tablet", made)
        made.set_state(Gst.State.PLAYING)
        return made

    def own_pipeline() -> Any | None:
        provider = Gst.DeviceProviderFactory.get_by_name("mfdeviceprovider")
        cameras = [d for d in provider.get_devices() or [] if is_own(d.get_display_name())
                   and d.get_device_class().startswith("Source/Video")]  # fmt: skip
        if not cameras:
            return None
        made = Gst.parse_bin_from_description(f"decodebin name=in ! {end_part}", False)
        pipeline, source = Gst.Pipeline(), cameras[0].create_element(None)
        pipeline.add(source)
        pipeline.add(made)
        pad = Gst.GhostPad.new("sink", made.get_by_name("in").get_static_pad("sink"))
        made.add_pad(pad)
        source.link(made)
        pictures("pc", pipeline)
        pipeline.set_state(Gst.State.PLAYING)
        return pipeline

    def failure(pipeline: Any) -> str | None:
        message = pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR)
        return message.parse_error()[0].message if message else None

    def feed() -> None:
        stdin = os.fdopen(sys.stdin.fileno(), "rb", buffering=0, closefd=False)
        while len(head := _read_exact(stdin, 4)) == 4:
            size = HEADER.unpack(head)[0]
            data = _read_exact(stdin, size & ~CONTROL)
            orders.put(("control", json.loads(data)) if size & CONTROL else ("unit", data))
        orders.put(("end", None))

    tablet, own, own_after = tablet_pipeline(), None, 0.0
    turned = FLIPS[0]
    threading.Thread(target=feed, daemon=True).start()
    emit("ready")
    while True:
        what, value = "", None
        with contextlib.suppress(queue.Empty):
            what, value = orders.get(timeout=1.0)
        if what == "end":
            break
        if what == "unit":
            tablet.get_by_name("src").emit("push-buffer", Gst.Buffer.new_wrapped(value))
            continue
        if what == "control":
            wanted[0] = value.get("auto", wanted[0])
            if "rotate" in value:
                turned = FLIPS[value["rotate"]]
                tablet.get_by_name("flip").set_property("method", turned)
        # The PC's own camera is only open while it is shown to someone.
        needed = wanted[0] == "pc" and slots["auto"].users > 0
        if own is not None and ((problem := failure(own)) or not needed):
            own.set_state(Gst.State.NULL)
            own = None
            if problem and needed:  # most often: another app uses it
                emit(f"busy {problem}")
                own_after = time.monotonic() + OWN_AGAIN
        if not needed:
            own_after = 0.0
        elif own is None and time.monotonic() >= own_after:
            own = own_pipeline()
            own_after = time.monotonic() + OWN_AGAIN
        if problem := failure(tablet):  # a picture that cannot be read
            emit(f"busy {problem}")
            tablet.set_state(Gst.State.NULL)
            tablet = tablet_pipeline()
            tablet.get_by_name("flip").set_property("method", turned)
    for end in ends:
        end()
    for pipeline in filter(None, (own, tablet)):
        pipeline.set_state(Gst.State.NULL)
    return 0
