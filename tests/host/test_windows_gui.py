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
