import ctypes
import threading
import time

import pytest
from padbridge.input.text_focus import Rect
from padbridge.platform import WINDOWS

if not WINDOWS:
    pytest.skip("Windows only", allow_module_level=True)

from ctypes import wintypes
from types import SimpleNamespace

from padbridge.windows.text_focus import (
    LINE,
    Element,
    UiaTextFinder,
    _Automation,
    editable,
    line_at,
)
from padbridge.windows.typing import events, type_key


def element(kind, *, name="", value=False, read_only=False, enabled=True):
    return Element(kind, name, enabled, value, read_only, Rect(10, 10, 400, 30))


@pytest.mark.parametrize(
    ("item", "expected"),
    [
        (element(50004), True),  # edit
        (element(50004, value=True, read_only=True), False),
        (element(50004, enabled=False), False),
        (element(50030), True),  # an editor's document
        (element(50030, value=True, read_only=True), False),  # a web page
        (element(50026, value=True), True),  # contenteditable
        (element(50016, value=True), True),  # a web form's number or date
        (element(50016), False),
        (element(50000), False),  # button
        (element(50020, name="TermControl"), True),
    ],
)
def test_what_counts_as_a_text_box(item, expected):
    assert editable(item) is expected


def test_a_tall_box_is_reported_by_the_tapped_line():
    tall = Rect(0, 100, 800, 600)
    assert line_at(tall, 300) == Rect(0, 300 - LINE / 2, 800, LINE)
    assert line_at(tall, 101).y == 100
    assert line_at(tall, None).y == 100
    assert line_at(Rect(0, 0, 9, 30), 5) == Rect(0, 0, 9, 30)


def test_a_text_box_without_a_size_takes_that_of_the_element_around_it():
    def item(*box, around=None):
        sides = dict(zip(("left", "top", "right", "bottom"), box, strict=True))
        return SimpleNamespace(CurrentBoundingRectangle=SimpleNamespace(**sides), around=around)

    automation = object.__new__(_Automation)
    automation._api = SimpleNamespace(
        RawViewWalker=SimpleNamespace(GetParentElement=lambda child: child.around)
    )
    editor = item(20, 30, 220, 130)
    assert automation._place(editor) == Rect(20, 30, 200, 100)
    assert automation._place(item(0, 0, 0, 0, around=editor)) == Rect(20, 30, 200, 100)
    assert automation._place(item(0, 0, 0, 0)) == Rect(0, 0, 0, 0)


def test_the_first_answer_may_take_longer():
    class Slow:
        def focused(self):
            return element(50004)

    def make():
        time.sleep(1.8)  # longer than later answers may take
        return Slow()

    finder = UiaTextFinder(make)
    finder.open()
    try:
        assert not finder._complained
        assert finder.current() == Rect(10, 10, 400, 30)
    finally:
        finder.close()


def test_keys_and_characters():
    assert events(0xFF08, True) == [(0x08, 0, 0)]
    assert events(0xFF51, False) == [(0x25, 0, 0x3)]
    assert events(0x61, True) == [(0, 0x61, 0x4)]
    assert len(events(0x101F600, True)) == 2  # an emoji takes two
    assert events(0xFFFFFF, True) == []


def test_a_real_edit_field_is_found_and_typed_into():
    """Windows' own edit control, in a window of this test."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
        wintypes.HINSTANCE, ctypes.c_void_p,
    ]  # fmt: skip
    for name in ("SetForegroundWindow", "SetFocus", "DestroyWindow"):
        getattr(user32, name).argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    ready, stop, made, text = threading.Event(), threading.Event(), {}, {}

    def window():
        edit = user32.CreateWindowExW(8, "EDIT", "", 0x90000000, 50, 60, 300, 30,
                                      None, None, None, None)  # fmt: skip
        user32.SetForegroundWindow(edit)
        user32.SetFocus(edit)
        made["edit"] = edit
        msg = wintypes.MSG()
        while not stop.is_set():
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            ready.set()
            time.sleep(0.005)
        buffer = ctypes.create_unicode_buffer(99)
        user32.GetWindowTextW(edit, buffer, 99)
        text["typed"] = buffer.value
        user32.DestroyWindow(edit)

    thread = threading.Thread(target=window)
    thread.start()
    finder = UiaTextFinder()
    try:
        assert ready.wait(5)
        finder.open()
        found = None
        for _ in range(20):
            found = finder.find(100, 75, finder.mark())
            if found:
                break
            time.sleep(0.1)
        if not found and user32.GetForegroundWindow() != made["edit"]:
            pytest.skip("Windows gave the focus to another window")
        assert found == Rect(50, 60, 300, 30)
        assert finder.find(500, 75, 0) is None  # a tap beside it
        assert finder.current() == found
        for char in "aZ?€x":
            for down in (True, False):
                type_key(ord(char) if ord(char) < 256 else 0x1000000 + ord(char), down)
        for down in (True, False):
            type_key(0xFF08, down)
        time.sleep(0.3)
    finally:
        stop.set()
        thread.join(5)
        finder.close()
    assert text["typed"] == "aZ?€"
