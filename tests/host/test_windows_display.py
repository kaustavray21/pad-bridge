import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from padbridge.windows import display, screens
from padbridge.windows.display import NOT_INSTALLED, Place, VirtualDisplay, physical_outputs
from padbridge.windows.screens import DisplayError, Screen

LAPTOP = Screen("D1", True, True, False, 0, 0, 1920, 1080, 144.0, "", True)
TV = Screen("D2", True, False, False, 1920, 0, 3840, 2160, 60.0, "TV", False)
OURS = Screen("D8", False, virtual=True)


class Desk:
    """Windows' display settings."""

    def __init__(self, *found):
        self.found = list(found)
        self.calls = []

    def screens(self):
        return self.found

    def attach(self, device, width, height, x, y):
        self.calls.append(("attach", width, height, x, y))
        self.found = [s for s in self.found if not s.virtual]
        self.found.append(Screen(device, True, False, True, x, y, width, height, 60.0))

    def drop_virtual(self):
        self.calls.append(("drop",))
        self.found = [OURS if s.virtual else s for s in self.found]


class Consumer:
    def __init__(self, *args):
        self.args, self.open = args, False

    def start(self):
        self.open = True

    def close(self):
        self.open = False


def make(desk, tmp_path):
    made = []

    def factory(*args):
        made.append(Consumer(*args))
        return made[-1]

    monitor = VirtualDisplay(
        1792, 1280, 30, consumer_factory=factory, api=desk, place=Place(tmp_path / "place.json"),
        appear_timeout=0.2,
    )  # fmt: skip
    return monitor, made


def test_the_monitor_comes_beside_the_others_and_goes_again(tmp_path):
    desk = Desk(LAPTOP, TV, OURS)
    monitor, made = make(desk, tmp_path)
    assert monitor.start().state == "ok"
    assert ("attach", 1792, 1280, 1920 + 3840, 0) in desk.calls
    assert made[0].open and made[0].args[0] == "D8"
    monitor.close()
    assert not made[0].open and desk.calls[-1] == ("drop",)


def test_a_duplicate_is_ended_before_the_monitor_extends_the_desktop(tmp_path):
    desk = Desk(LAPTOP, OURS)
    monitor, _ = make(desk, tmp_path)
    monitor.start()
    assert [c[0] for c in desk.calls] == ["drop", "attach"]


def test_it_returns_to_where_the_user_put_it(tmp_path):
    desk = Desk(LAPTOP, OURS)
    monitor, _ = make(desk, tmp_path)
    monitor.start()
    moved = Screen("D8", True, False, True, -1792, 50, 1792, 1280, 60.0)
    desk.found[-1] = moved
    assert monitor.check() is None
    assert monitor.input_backend.origin == (-1792, 50)
    monitor.close()
    monitor, _ = make(desk, tmp_path)
    monitor.start()
    assert desk.calls[-1] == ("attach", 1792, 1280, -1792, 50)
    monitor.close()


def test_without_the_driver_it_says_so(tmp_path):
    monitor, made = make(Desk(LAPTOP), tmp_path)
    result = monitor.start()
    assert (result.state, result.detail) == ("failed", NOT_INSTALLED)
    assert made == []


def test_turned_off_in_windows_is_noticed(tmp_path):
    desk = Desk(LAPTOP, OURS)
    monitor, made = make(desk, tmp_path)
    monitor.start()
    desk.drop_virtual()
    assert monitor.check().state == "failed"
    assert not made[0].open


def test_the_tablets_own_monitor_is_not_offered_for_mirroring():
    shown = Screen("D8", True, False, True, 1920, 0, 1792, 1280, 60.0)
    found = physical_outputs(lambda: [LAPTOP, shown, TV])
    assert [(o.id, o.name) for o in found] == [("D2", "TV"), ("D1", "Built-in display")]


def target(path):
    return bytes(164) + path.encode("utf-16-le").ljust(256, b"\0")


OUR_TARGET = target(r"\\?\DISPLAY#MTT1337#1&28a6823a")
PANEL = target(r"\\?\DISPLAY#BOE0A11#5&ed3003e")


@pytest.fixture
def paths(monkeypatch):
    """Each path names its monitor in its first byte."""
    now, applied = [], []
    monkeypatch.setattr(screens, "_paths", lambda: (list(now), 2, b"modes"))
    monkeypatch.setattr(
        screens, "_device_info",
        lambda kind, size, adapter, item: OUR_TARGET if adapter[:1] == b"V" else PANEL,
    )  # fmt: skip

    class User32:
        @staticmethod
        def SetDisplayConfig(count, data, *rest):
            applied.append((count, data))
            return 0

    monkeypatch.setattr(screens, "user32", User32)
    return now, applied


def path(kind):
    return bytes(20) + kind + bytes(51)


def test_only_our_monitor_is_taken_out(paths):
    now, applied = paths
    now += [path(b"P"), path(b"V")]
    assert screens.virtual_in_use()
    screens.drop_virtual()
    assert applied == [(1, path(b"P"))]


def test_nothing_changes_without_our_monitor(paths):
    now, applied = paths
    now.append(path(b"P"))
    assert not screens.virtual_in_use()
    screens.drop_virtual()
    assert applied == []


def test_the_last_display_is_never_turned_off(paths):
    now, applied = paths
    now.append(path(b"V"))
    with pytest.raises(DisplayError, match="only display"):
        screens.drop_virtual()
    assert applied == []


def test_a_damaged_place_is_ignored(tmp_path):
    (tmp_path / "p").write_text("{")
    assert display.Place(tmp_path / "p").load() is None


class LockedDesk(Desk):
    """Windows refuses changes while the PC is locked."""

    locked = False

    def drop_virtual(self):
        if self.locked:
            raise DisplayError("code 5")
        super().drop_virtual()

    @property
    def shown(self):
        return any(s.virtual and s.attached for s in self.found)


@pytest.fixture
def left(monkeypatch):
    made = display.Leftover(0.01)
    monkeypatch.setattr(display, "leftover", made)
    yield made
    made.keep()


def test_a_monitor_left_by_the_lock_screen_goes_after_unlocking(tmp_path, left):
    desk = LockedDesk(LAPTOP, OURS)
    monitor, _ = make(desk, tmp_path)
    monitor.start()
    desk.locked = True
    monitor.close()
    time.sleep(0.05)
    assert desk.shown
    desk.locked = False
    end = time.monotonic() + 3
    while desk.shown:
        assert time.monotonic() < end
        time.sleep(0.01)


def test_a_monitor_that_is_wanted_again_stays(tmp_path, left):
    desk = LockedDesk(LAPTOP, OURS)
    monitor, _ = make(desk, tmp_path)
    monitor.start()
    desk.locked = True
    monitor.close()
    desk.locked = False
    again, _ = make(desk, tmp_path)
    assert again.start().state == "ok"
    time.sleep(0.05)
    assert desk.shown
    again.close()
    assert not desk.shown
