import asyncio
import os

import pytest
from padbridge.input.text_focus import Rect, TextWatch, message
from padbridge.linux.display.displayconfig import logical_area
from padbridge.linux.ibus_focus import CursorState, address
from padbridge.transport.server import HostServer

from tests.host.test_touch import FakeBackend
from tests.host.test_transport import GEOMETRY, KEY, KEYS, FakeTablet, touch_msg, until

AREA = Rect(1000, 0, 1000, 500)
BOX = Rect(1200, 100, 300, 40)


class Finder:
    def __init__(self, box=BOX):
        self.box, self.asked, self.closed = box, [], False

    def open(self):
        pass

    def mark(self):
        return 7

    def find(self, x, y, mark):
        self.asked.append((x, y, mark))
        return self.box if self.box and self.box.holds(x, y) else None

    def current(self):
        return self.box

    def close(self):
        self.closed = True


def contact(action, x=0.3, y=0.24, slot=0):
    return [{"id": slot, "action": action, "x": x, "y": y}]


@pytest.fixture
async def watch():
    sent, finder = [], Finder()

    async def send(msg):
        sent.append(msg)

    w = TextWatch(finder, lambda: AREA, send, look_after=(0, 0.01), watch_seconds=0.02)
    w.sent, w.finder = sent, finder
    yield w
    await w.close()
    assert finder.closed


SHOWN = {"type": "text_focus", "active": True, "rect": {"x": 0.2, "y": 0.2, "w": 0.3, "h": 0.08}}
HIDDEN = {"type": "text_focus", "active": False}


async def test_a_tap_in_a_text_box_is_reported_until_the_cursor_leaves(watch):
    watch.touched(contact("down"))
    watch.touched(contact("up"))
    await until(lambda: watch.sent)
    assert watch.finder.asked[0] == (1300, 120, 7)
    assert watch.sent == [SHOWN | {"tapped": True}]
    watch.finder.box = BOX._replace(y=150)
    await until(lambda: len(watch.sent) == 2)
    assert "tapped" not in watch.sent[1]
    assert watch.sent[1]["rect"]["y"] == 0.3
    watch.finder.box = None
    await until(lambda: len(watch.sent) == 3)
    assert watch.sent[2] == HIDDEN


@pytest.mark.parametrize("now", [None, Rect(10, 10, 50, 20)])  # no box, or on another monitor
async def test_a_tap_that_takes_the_cursor_away_reports_that_at_once(watch, now):
    watch._look_after, watch._watch_seconds = (0, 0.01, 0.01, 9), 9
    watch.touched(contact("down"))
    watch.touched(contact("up"))
    await until(lambda: watch.sent)
    watch.finder.box = now
    watch.touched(contact("down", y=0.9))
    watch.touched(contact("up", y=0.9))
    await until(lambda: len(watch.sent) == 2)
    assert watch.sent[1] == HIDDEN


async def test_each_tap_reports_again_so_a_closed_keyboard_comes_back(watch):
    for count in (1, 2):
        watch.touched(contact("down"))
        watch.touched(contact("up"))
        await until(lambda count=count: len(watch.sent) == count)
    assert watch.sent == [SHOWN | {"tapped": True}] * 2


@pytest.mark.parametrize(
    "contacts",
    [
        [contact("down"), contact("move", x=0.5), contact("up", x=0.3)],  # a drag
        [contact("down"), contact("cancel")],
        [contact("down"), contact("down", slot=1), contact("up", slot=1), contact("up")],
        [contact("down", x=0.9), contact("up", x=0.9)],  # beside the box
        [contact("up")],
    ],
)
async def test_anything_else_reports_nothing(watch, contacts):
    for c in contacts:
        watch.touched(c)
    await asyncio.sleep(0.08)
    assert watch.sent == []


async def test_a_box_on_another_monitor_is_not_reported(watch):
    watch.finder.find = lambda *_: Rect(10, 10, 50, 20)
    watch.touched(contact("down"))
    watch.touched(contact("up"))
    await asyncio.sleep(0.08)
    assert watch.sent == []


async def test_a_failing_finder_does_not_end_anything(watch):
    def fail(*_):
        raise OSError("gone")

    watch.finder.find = fail
    watch.touched(contact("down"))
    watch.touched(contact("up"))
    await asyncio.sleep(0.05)
    assert watch.sent == []


def test_only_the_part_on_the_monitor_is_reported():
    rect = message(Rect(900, 450, 2000, 100), AREA)["rect"]
    assert rect == {"x": 0.0, "y": 0.9, "w": 1.0, "h": 0.1}


def cursor():
    now = [0.0]
    state = CursorState(clock=lambda: now[0])
    return state, now


def test_gnome_names_the_box_with_the_cursor():
    state, now = cursor()
    mark = state.events
    state.call("/ctx2", "FocusIn")
    state.call("/ctx2", "SetCursorLocation", (48, 192, 0, 36))
    assert state.find(900, mark) is None  # the place may still be that of the box before
    now[0] = 0.1
    assert state.find(900, mark) == Rect(48, 192, 0, 36)
    assert state.find(900, state.events) is None  # a tap elsewhere that changed nothing
    assert state.find(200, state.events) == Rect(48, 192, 0, 36)  # again in the same box
    state.call("/ctx1", "FocusOut")
    assert state.current() is not None
    state.call("/ctx2", "FocusOut")
    assert state.current() is None


def test_a_closed_window_does_not_leave_its_box_behind():
    state, now = cursor()
    for member, args in [
        ("SetCursorLocation", (48, 126, 0, 36)), ("SetCursorLocation", (0, 0, 0, 0)),
        ("FocusOut", ()), ("SetCursorLocation", (48, 126, 0, 36)), ("FocusIn", ()),
    ]:  # fmt: skip
        state.call("/c", member, args)
    now[0] = 1
    assert state.current() is None
    assert state.find(130, 0) is None


def test_an_empty_place_means_no_box():
    state, _ = cursor()
    state.call("/c", "SetCursorLocation", (1, 1, 0, 9))
    state.call("/c", "SetCursorLocation", (0, 0, 0, 0))
    assert state.current() is None


@pytest.mark.skipif(os.name == "nt", reason="IBus is for Linux")
def test_the_address_of_the_running_ibus(tmp_path):
    def write(name, pid, where):
        (tmp_path / name).write_text(
            f"# comment\nIBUS_ADDRESS=unix:path={where},guid=1\nIBUS_DAEMON_PID={pid}\n"
        )

    assert address(tmp_path, {}) is None
    write("m-unix-wayland-9", 2**22 + 1, "old")
    write("m-unix-wayland-0", os.getpid(), "right")
    assert address(tmp_path, {}) == "unix:path=right,guid=1"
    write("m-unix-wayland-1", os.getpid(), "other")
    os.utime(tmp_path / "m-unix-wayland-1", (1, 1))
    assert address(tmp_path, {"WAYLAND_DISPLAY": "wayland-1"}) == "unix:path=other,guid=1"
    assert address(tmp_path, {"IBUS_ADDRESS": "x"}) == "x"


def test_where_the_monitor_is_on_the_desktop():
    def state(mode):
        modes = [("m", 1792, 1280, 60.0, 1.0, [1.0], {"is-current": True})]
        specs = [("Meta-0", "v", "p", "s")]
        return (
            1,
            [(specs[0], modes, {})],
            [(1920, 10, 2.0, 0, False, specs, {})],
            {"layout-mode": mode},
        )

    assert logical_area(state(1), "Meta-0") == (1920, 10, 896, 640)
    assert logical_area(state(2), "Meta-0") == (1920, 10, 1792, 1280)
    assert logical_area(state(1), "Meta-1") is None


class Typing(FakeBackend):
    def type_key(self, keysym, pressed):
        self.calls.append(("key", keysym, pressed))


async def test_typing_and_text_boxes_over_a_connection(caplog):
    from padbridge.input.touch import TouchInjector
    from padbridge.protocol.handshake import ClientHandshake

    backend, finder = Typing(), Finder(Rect(1000, 0, 1000, 400))
    injector = TouchInjector(backend, 1280, 720)
    srv = HostServer(
        KEYS.get, port=0, touch=lambda: injector, text_finder=lambda: finder,
        monitor_area=lambda: AREA,
    )  # fmt: skip
    await srv.start()
    try:
        tablet = FakeTablet(srv.port)
        await tablet.open()
        caps = ["video.h264", "input.touch", "input.text", "input.keyboard", "input.text_focus"]
        hs = ClientHandshake("pad-01", KEY, capabilities=caps, app_version="t", model="t",
                             android_sdk=34)  # fmt: skip
        await tablet.send(hs.receive_challenge(await tablet.recv()))
        assert "input.text_focus" in hs.receive_welcome(await tablet.recv()).capabilities
        await tablet.send(GEOMETRY)
        await tablet.send(touch_msg(1, 1, "down"))
        await tablet.send(touch_msg(2, 1, "up"))
        assert (await tablet.recv_until("text_focus"))["tapped"] is True
        backend.calls.clear()
        await tablet.send({"type": "text", "seq": 3, "t_us": 1, "text": "s€"})
        ack = await tablet.recv_until("input_ack")
        assert (ack["up_to_seq"], ack["status"]) == (3, "accepted")
        await tablet.send({"type": "key", "seq": 4, "t_us": 1, "keysym": 0xFF08, "pressed": True})
        await tablet.recv_until("input_ack")
        await tablet.send({"type": "text", "seq": 5, "t_us": 1, "text": "\x1b"})
        assert (await tablet.recv_until("error"))["code"] == "invalid_message"
        assert [c[1] for c in backend.calls] == [0x73, 0x73, 0x10020AC, 0x10020AC, 0xFF08]
        tablet.close()
        await until(lambda: ("key", 0xFF08, False) in backend.calls)  # not stuck
        await until(lambda: finder.closed)
    finally:
        await srv.close()
    assert "€" not in caplog.text


async def test_typing_needs_its_capability():
    srv = HostServer(KEYS.get, port=0)
    await srv.start()
    try:
        tablet = FakeTablet(srv.port)
        session = await tablet.connect()
        assert "input.text_focus" not in session.capabilities
        await tablet.send({"type": "text", "seq": 1, "t_us": 1, "text": "a"})
        assert (await tablet.recv_until("error"))["code"] == "capability_missing"
        tablet.close()
    finally:
        await srv.close()
