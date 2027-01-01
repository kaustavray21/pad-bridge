"""Touch injection. Windows wants every finger in every call, and lifts fingers that it has not
heard of for a moment, so the last positions are repeated while any finger is down."""

from __future__ import annotations

import ctypes
import logging
import threading
from collections.abc import Callable
from ctypes import wintypes

from padbridge.input import touch as shared
from padbridge.windows import typing

log = logging.getLogger("padbridge.input")

PT_TOUCH = 2
IN_RANGE, IN_CONTACT, DOWN, UPDATE, UP = 0x2, 0x4, 0x10000, 0x20000, 0x40000
MAX_CONTACTS = 10
FEEDBACK_NONE = 3
REPEAT_SECONDS = 0.05


class _Pointer(ctypes.Structure):  # POINTER_INFO
    _fields_ = (
        ("type", wintypes.DWORD), ("id", wintypes.UINT), ("frame", wintypes.UINT),
        ("flags", wintypes.UINT), ("source", wintypes.HANDLE), ("window", wintypes.HWND),
        ("pixel", wintypes.POINT), ("himetric", wintypes.POINT), ("pixel_raw", wintypes.POINT),
        ("himetric_raw", wintypes.POINT), ("time", wintypes.DWORD), ("history", wintypes.UINT),
        ("data", ctypes.c_int), ("keys", wintypes.DWORD), ("counter", ctypes.c_uint64),
        ("button", ctypes.c_int),
    )  # fmt: skip


class Contact(ctypes.Structure):  # POINTER_TOUCH_INFO
    _fields_ = (
        ("pointer", _Pointer), ("touch_flags", wintypes.UINT), ("touch_mask", wintypes.UINT),
        ("area", wintypes.RECT), ("area_raw", wintypes.RECT), ("orientation", wintypes.UINT),
        ("pressure", wintypes.UINT),
    )  # fmt: skip


def _inject(contacts: list[tuple[int, int, int, int]]) -> None:
    """(finger, flags, x, y) for each finger. Raises OSError if Windows refuses."""
    array = (Contact * len(contacts))()
    for item, (finger, flags, x, y) in zip(array, contacts, strict=True):
        item.pointer.type, item.pointer.id, item.pointer.flags = PT_TOUCH, finger, flags
        item.pointer.pixel = wintypes.POINT(x, y)
        item.touch_mask = 0x1  # the contact area is given
        item.area = wintypes.RECT(x - 2, y - 2, x + 2, y + 2)
    if not ctypes.WinDLL("user32", use_last_error=True).InjectTouchInput(len(contacts), array):
        raise ctypes.WinError(ctypes.get_last_error())


def _initialize() -> None:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    if not user32.InitializeTouchInjection(MAX_CONTACTS, FEEDBACK_NONE):
        raise ctypes.WinError(ctypes.get_last_error())


class WindowsTouch:
    """A TouchBackend. ``origin`` is the monitor's place on the desktop."""

    def __init__(
        self,
        origin: Callable[[], tuple[int, int]],
        *,
        inject: Callable[[list[tuple[int, int, int, int]]], None] = _inject,
        initialize: Callable[[], None] = _initialize,
        repeat: float = REPEAT_SECONDS,
    ) -> None:
        self.origin = origin()
        self._inject, self._initialize, self._repeat = inject, initialize, repeat
        self._ready = False
        self._lock = threading.Lock()
        self._places: dict[int, tuple[int, int]] = {}
        self._changed = threading.Event()
        self._thread: threading.Thread | None = None
        self._closed = False

    def _place(self, x: float, y: float) -> tuple[int, int]:
        return self.origin[0] + int(x), self.origin[1] + int(y)

    def _send(self, changed: int | None = None, flags: int = 0) -> None:
        """Caller holds the lock."""
        frame = [
            (finger, flags if finger == changed else IN_RANGE | IN_CONTACT | UPDATE, x, y)
            for finger, (x, y) in self._places.items()
        ]
        if not frame:
            return
        try:
            self._inject(frame)
        except OSError as exc:
            # Refused over an administrator's window or the lock screen, which also lifts all.
            log.debug("touch refused", extra={"fields": {"detail": str(exc)}})
            self._places.clear()

    def touch_down(self, slot: int, x: float, y: float) -> None:
        with self._lock:
            if len(self._places) >= MAX_CONTACTS or self._closed:
                return
            if not self._ready:
                self._initialize()
                self._ready = True
            self._places[slot] = self._place(x, y)
            self._send(slot, IN_RANGE | IN_CONTACT | DOWN)
        if self._thread is None:
            self._thread = threading.Thread(target=self._keep, name="touch-repeat", daemon=True)
            self._thread.start()
        self._changed.set()

    def touch_motion(self, slot: int, x: float, y: float) -> None:
        with self._lock:
            if slot in self._places:
                self._places[slot] = self._place(x, y)
                self._send()

    def touch_up(self, slot: int) -> None:
        with self._lock:
            if slot in self._places:
                self._send(slot, UP)
                self._places.pop(slot, None)

    def type_key(self, keysym: int, pressed: bool) -> None:
        typing.type_key(keysym, pressed)

    def _keep(self) -> None:
        while not self._closed:
            with self._lock:
                self._send()
                idle = not self._places
            if idle:
                self._changed.clear()
                with self._lock:
                    if self._places or self._closed:
                        continue
                self._changed.wait()
            else:
                threading.Event().wait(self._repeat)

    def close(self) -> None:
        for slot in list(self._places):
            self.touch_up(slot)
        self._closed = True
        self._changed.set()


class TouchInjector(shared.TouchInjector):
    def prime(self) -> None:
        """Nothing to do: Windows apps notice the first touch."""
