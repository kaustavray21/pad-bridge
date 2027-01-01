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
