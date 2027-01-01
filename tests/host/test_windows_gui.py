"""The Windows window, without showing it. Needs PySide6, which GitHub's tests do not install."""

import os
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)
pytest.importorskip("PySide6.QtWidgets")

from padbridge.config import Config
from padbridge.gui.state import HostState
from padbridge.windows.gui import frame, theme, work
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    made = QApplication.instance() or QApplication([])
    made.setStyle("Fusion")
    for name in ("segoeui.ttf", "SegoeIcons.ttf"):
        QFontDatabase.addApplicationFont(rf"C:\Windows\Fonts\{name}")
    theme.install(made)
    work.prepare()
    return made


def state(**changes):
    values = {
        "active": True, "at_login": False, "wireless": True, "known": [],
        "snapshot": {"settings": Config().window_settings(), "components": {}},
    }  # fmt: skip
    return HostState(**values | changes)


@pytest.fixture
def window(app, monkeypatch):
    from padbridge.windows.gui import window as module

    monkeypatch.setattr(module.Poller, "start", lambda self: None)
    made = module.Window(read=state)
    yield made
    made.quitting = True
    made.close()


def test_the_window_opens_without_mica(window, monkeypatch):
    monkeypatch.setattr(frame, "mica_wanted", lambda: True)
    monkeypatch.setattr(frame, "dress", lambda *_: False)
    theme.current().apply()
    assert not theme.current().mica
    assert "transparent; }\n    #content" not in theme.current()._app.styleSheet()


def test_mica_needs_windows_11_transparency_and_no_high_contrast(monkeypatch):
    class Version:
        build = frame.MICA_BUILD

    monkeypatch.setattr(frame.sys, "getwindowsversion", lambda: Version)
    monkeypatch.setattr(frame, "_setting", lambda *_: 1)
    monkeypatch.setattr(frame, "high_contrast", lambda: False)
    assert frame.mica_wanted()
    monkeypatch.setattr(frame, "high_contrast", lambda: True)
    assert not frame.mica_wanted()
    monkeypatch.setattr(frame, "high_contrast", lambda: False)
    monkeypatch.setattr(frame, "_setting", lambda *_: 0)
    assert not frame.mica_wanted()
    monkeypatch.setattr(frame, "_setting", lambda *_: 1)
    Version.build = 19045
    assert not frame.mica_wanted()


WINDOWS_BLUE = ["#99ebff", "#4cc2ff", "#0091f8", "#0078d4", "#0067c0", "#003e92", "#001a68"]
YELLOW = ["#fff8c0", "#fff07a", "#ffe94d", "#ffe100", "#ffd500", "#e0b800", "#b89600"]


@pytest.mark.parametrize("shades", [[], WINDOWS_BLUE, YELLOW, ["#101010"] * 7, ["#f5f5f5"] * 7])
@pytest.mark.parametrize("dark", [True, False])
def test_every_text_can_be_read_with_any_accent_colour(shades, dark):
    c = theme.with_accent(theme.DARK if dark else theme.LIGHT, shades, dark)
    for text in (c.text, c.dim, c.accent, c.good, c.warn, c.bad):
        for behind in (c.window, c.card):
            assert theme.contrast(text, behind) >= theme.READABLE
    assert theme.contrast(c.accent, c.accent_soft) >= theme.READABLE
    assert theme.contrast(c.on_accent, c.accent) >= theme.READABLE
    assert theme.contrast(c.dim, c.accent_soft) >= theme.READABLE


def test_windows_own_shade_is_kept_when_it_can_be_read():
    assert theme.with_accent(theme.DARK, WINDOWS_BLUE, True).accent == "#4cc2ff"
    assert theme.with_accent(theme.LIGHT, WINDOWS_BLUE, False).accent == "#0067c0"


def test_the_marker_follows_the_open_page(window):
    window.resize(980, 700)
    window._place_marker()
    for title in ("Settings", "Devices"):
        window.show_page(title)
        nav = window._group.checkedButton()
        assert nav.accessibleName() == title
        assert nav.y() < window._marker.y() < nav.y() + nav.height()


def test_the_side_bar_names_the_connected_device(window):
    session = {"key_id": "pad-1", "client": {"name": "A tablet with a really long name" * 2}}
    window.show_state(state(snapshot={"settings": {}, "components": {}, "session": session}))
    assert window._status.accessibleName() == session["client"]["name"]
    window.show_state(state(active=False, snapshot=None))
    assert window._status.accessibleName() == "Stopped"


def test_a_narrow_window_keeps_the_names_for_screen_readers(window):
    window.resize(500, 640)
    window._fit()
    assert window._brand.isHidden()
    assert [b.accessibleName() for b in window._group.buttons()] == [
        "Devices", "Display", "Sound", "Settings", "Diagnostics",
    ]  # fmt: skip


TABLET = {"key_id": "pad-1", "device_id": "a" * 16, "name": "Pad", "last_seen": "2027-01-01"}
SESSION = {"key_id": "pad-1", "client": {"name": "Pad"}, "route": "wireless", "rtt_ms": 8.4}


def connected(**snapshot):
    parts = {
        "display": {"state": "ok"}, "encoder": {"state": "ok", "detail": "29.8 fps, 12 Mbit/s"},
    }  # fmt: skip
    return state(
        known=[TABLET],
        snapshot={"settings": {}, "components": parts, "session": SESSION} | snapshot,
    )


def test_the_large_card_says_what_to_do_next():
    from padbridge.windows.gui.hero import APART, BROKEN, EXTENDED, MIRRORED, view

    assert view(state(active=False, snapshot=None)).action == "start"
    assert view(state(snapshot=None)).action == ""  # starting
    assert view(state()).action == "pair"
    old = {"key_id": "pad-0", "device_id": None, "name": "Old", "last_seen": "2026-12-01"}
    away = view(state(known=[old, TABLET]))
    assert (away.action, away.device, away.scene) == ("connect", "pad-1", APART)
    assert view(state(known=[old])).action == ""  # it cannot be called over
    here = view(connected())
    assert (here.action, here.device, here.scene) == ("disconnect", "pad-1", EXTENDED)
    assert here.facts == ("Wi-Fi", "8 ms delay", "30 pictures per second")
    assert view(connected(mirror={"state": "showing"})).scene == MIRRORED
    failed = {"display": {"state": "failed", "detail": "no driver"}}
    assert view(connected(components=failed)).scene == BROKEN


def texts(widget):
    from PySide6.QtWidgets import QPushButton

    return [
        b.text() for b in widget.findChildren(QPushButton) if b.text() and b.isVisibleTo(widget)
    ]


def test_a_paired_device_can_be_connected_without_a_search(window):
    page = window._pages[0]
    window.show_state(state(known=[TABLET]))
    assert texts(page._paired) == ["Connect"]
    window.show_state(connected())
    assert texts(page._paired) == []  # the large card has Disconnect
    assert texts(page._hero) == ["Disconnect"]


def test_the_large_card_acts_on_its_device(window, monkeypatch):
    page = window._pages[0]
    ran = []
    monkeypatch.setattr(page, "_run", lambda command, device: ran.append((command, device.key_id)))
    monkeypatch.setattr(page, "_connect", lambda device: ran.append(("connect", device.key_id)))
    window.show_state(connected())
    page._hero._buttons["disconnect"][0].click()
    window.show_state(state(known=[TABLET]))
    page._hero._buttons["connect"][0].click()
    assert ran == [("disconnect", "pad-1"), ("connect", "pad-1")]


class FakeBrowser:
    """Like network.NearbyBrowser, which calls back on a thread of its own."""

    def __init__(self, on_change):
        self.tell, self.found, self.error, self.log = on_change, [], "", []

    def start(self):
        self.log.append("start")

    def stop(self):
        self.log.append("stop")
        self.found = []


@pytest.fixture
def searching(window, app, monkeypatch):
    from padbridge.windows.gui import searching as module

    page, made = window._pages[0], []
    timers = []

    def later(seconds, call):
        timers.append((seconds, call))
        return lambda: None

    def make(tell):
        made.append(FakeBrowser(tell))
        return made[-1]

    monkeypatch.setattr(module, "later", later)
    monkeypatch.setattr(module, "NearbyBrowser", make)
    browser = module.PatientBrowser(lambda: page._search.changed(), make)
    page._search._browser, page._search._later = browser, later
    window.show_state(state(known=[TABLET]))

    def settle():
        browser._worker.submit(lambda: None).result(5)
        for _ in range(3):
            app.processEvents()

    return page, made[0], timers, settle


def test_the_page_searches_only_after_a_click_and_stops_by_itself(searching):
    from padbridge.nearby import Nearby

    page, browser, timers, settle = searching
    page.window().show_page("Devices")
    settle()
    assert browser.log == [] and page._find.text() == "Search"
    page._find.click()
    settle()
    assert browser.log == ["start"] and timers[0][0] == 30
    assert not page._spinner.isHidden() and not page._find.isEnabled()
    browser.found = [Nearby("b" * 16, "New pad")]
    browser.tell()
    settle()
    assert texts(page._nearby) == ["Pair"]
    timers[0][1]()
    settle()
    assert browser.log == ["start", "stop"] and page._spinner.isHidden()
    assert texts(page._nearby) == ["Pair"]  # the results stay
    assert page._find.text() == "Search again" and page._find.isEnabled()


def test_leaving_and_connecting_end_the_search(searching, monkeypatch):
    page, browser, _, settle = searching
    monkeypatch.setattr(page._window, "background", lambda *_: None)
    page._find.click()
    page._run("connect", page._devices[0])
    settle()
    assert browser.log == ["start", "stop"]
    page._find.click()
    page.hideEvent(None)
    settle()
    assert browser.log == ["start", "stop"] * 2 and page._find.text() == "Search"


def test_an_answer_to_an_earlier_search_is_ignored(searching):
    from padbridge.nearby import Nearby

    page, browser, _, settle = searching
    page._find.click()
    settle()
    browser.found = [Nearby("b" * 16, "Late")]
    browser.tell()
    page._search.clear()
    page._find.click()
    settle()
    assert page._search.found == []


def test_a_search_that_cannot_work_says_why(searching):
    page, browser, _, settle = searching

    def start():
        browser.error = "This PC is not connected to a network"

    browser.start = start
    page._find.click()
    settle()
    assert page._search.state == "finished" and page._spinner.isHidden()
    assert "not connected to a network" in page._search.error


@pytest.mark.parametrize("on", [True, False])
def test_things_move_only_if_windows_animates(window, app, monkeypatch, on):
    from PySide6.QtTest import QTest

    monkeypatch.setattr(frame, "animations", lambda: on)
    window.show_state(state())
    window.show()
    app.processEvents()
    window.show_page("Display")
    body = window._pages[1].widget()
    assert (body.graphicsEffect() is not None) is on
    app.processEvents()
    choice = next(b for b in window._pages[1]._size._group.buttons() if not b.isChecked())
    choice.setChecked(True)
    assert (choice._lit == 1.0) is not on
    QTest.qWait(300)
    assert body.graphicsEffect() is None and choice._lit == 1.0
    assert window._marker.y() > window._group.button(0).y() + 20
    window.hide()


def test_the_thin_scroll_bar_scrolls_and_rests(window, app):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    window.resize(500, 420)
    window.show_state(connected())
    window.show()
    app.processEvents()
    page = window._pages[0]
    bar, thin = page.verticalScrollBar(), page._thin
    assert bar.maximum() > 0 and thin.isVisible()
    QTest.mousePress(thin, Qt.MouseButton.LeftButton, pos=QPoint(8, thin.height() - 2))
    QTest.mouseRelease(thin, Qt.MouseButton.LeftButton, pos=QPoint(8, thin.height() - 2))
    assert bar.value() == bar.maximum()
    window.show_page("Display")
    window.show_page("Devices")
    window.hide()


def test_the_keyboard_brings_what_it_reaches_into_view(window, app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window.resize(500, 420)
    window.show_state(connected())
    window.show()
    window.activateWindow()
    app.processEvents()
    page, seen = window._pages[0], set()
    for _ in range(25):
        QTest.keyClick(app.focusWidget() or window, Qt.Key.Key_Tab)
        app.processEvents()
        focus = app.focusWidget()
        if focus is None or not page.widget().isAncestorOf(focus):
            continue
        seen.add(focus.accessibleName() or focus.text())
        top = focus.mapTo(page.viewport(), focus.rect().topLeft()).y()
        assert 0 <= top <= page.viewport().height() - focus.height()
    assert {"Disconnect", "Forget Pad", "Pair"} <= seen
    window.hide()


def test_the_pairing_dialog_shows_only_what_can_be_done(window):
    from padbridge.windows.gui.pairing import PairDialog

    dialog = PairDialog(window, print)
    assert texts(dialog) == ["Cancel"]
    dialog.on_event({"event": "code", "code": "482915", "device": "Pad"})
    assert sorted(texts(dialog)) == ["Cancel", "Different", "Same code"]
    dialog.close()


def test_only_the_open_page_does_work(window, app, monkeypatch):
    from padbridge.windows.gui import pages

    asked = []
    monkeypatch.setattr(pages.setup, "firewall_allowed", lambda: bool(asked.append(1)) or True)
    window.show()
    for _ in range(3):
        window.show_state(connected())
    assert asked == []
    assert window._pages[0].verticalScrollBar().value() == 0
    window.show_page("Settings")
    assert window._pages[3]._wireless.isChecked()  # up to date at once
    for _ in range(50):
        app.processEvents()
        if asked:
            break
    assert asked
    window.hide()
