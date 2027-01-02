import sys

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)
pytest.importorskip("PySide6")

from padbridge.windows import viewer
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication


@pytest.fixture
def shown(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    sent = []
    monkeypatch.setattr(viewer, "emit_input", sent.append)
    window = viewer.Picture(True)
    window.resize(1000, 500)
    window.video = (500, 500)
    yield window, sent
    window.deleteLater()
    app.processEvents()


def key(name, text="", mods=Qt.KeyboardModifier.NoModifier, kind=QEvent.Type.KeyPress):
    return QKeyEvent(kind, name, mods, text)


def test_a_click_is_placed_in_the_picture_not_in_the_black_borders(shown):
    window, sent = shown
    left = Qt.MouseButton.LeftButton
    where = QPointF(500, 250)
    window.mousePressEvent(
        QMouseEvent(QEvent.Type.MouseButtonPress, where, where, left, left,
                    Qt.KeyboardModifier.NoModifier)
    )  # fmt: skip
    assert sent == [{"t": "button", "b": 1, "down": True, "x": 0.5, "y": 0.5}]


def test_keys_arrive_by_name_and_text(shown):
    window, sent = shown
    QApplication.sendEvent(window, key(Qt.Key.Key_Tab))
    QApplication.sendEvent(window, key(Qt.Key.Key_A, "a"))
    assert [(k["name"], k["text"]) for k in sent] == [("Tab", ""), ("a", "a")]


def test_altgr_types_a_character(shown):
    window, sent = shown
    mods = Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ControlModifier
    QApplication.sendEvent(window, key(Qt.Key.Key_Q, "@", mods))
    assert (sent[0]["text"], sent[0]["alt"], sent[0]["ctrl"]) == ("@", False, False)


def test_alt_left_goes_back_in_android(shown):
    window, sent = shown
    QApplication.sendEvent(window, key(Qt.Key.Key_Left, "", Qt.KeyboardModifier.AltModifier))
    assert sent == [{"t": "nav", "a": "back"}]


@pytest.mark.parametrize("decoder", ["gpu", "cpu"])
def test_the_picture_is_fitted_with_borders(decoder):
    text = viewer.pipeline_description(decoder, 1920, 1080)
    assert "add-borders=true" in text and "width=1920,height=1080" in text


def test_it_says_that_it_waits_until_the_first_picture(shown):
    window, _ = shown
    window.bar.hide()

    def grey():
        picture = window.grab().toImage()
        return any(
            picture.pixelColor(x, y).lightness() > 60
            for x in range(300, 700, 2) for y in range(230, 270, 2)
        )  # fmt: skip

    assert grey()
    window.offer(bytes(1000 * 500 * 4), 1000, 500)
    window._take()
    assert not grey()


def test_the_window_shows_before_the_decoder_loads(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(viewer, "QApplication", lambda _args: app)
    area = app.primaryScreen().geometry()
    screen = viewer.screens.Screen("D", True, width=area.width(), height=area.height())
    monkeypatch.setattr(viewer.screens, "screens", lambda: [screen])
    for name in ("cover", "bring_to_front"):
        monkeypatch.setattr(viewer.screens, name, lambda *_: None)
    monkeypatch.setattr(viewer.screens, "display_of", lambda _window: "D")
    monkeypatch.setattr(viewer, "emit", lambda _line: None)
    seen = []

    def load():
        seen.extend(w.isVisible() for w in app.topLevelWidgets() if isinstance(w, viewer.Picture))
        raise RuntimeError("stop here")

    monkeypatch.setattr("padbridge.display.consumer._gst", load)
    with pytest.raises(RuntimeError, match="stop here"):
        viewer._run("D", "auto", True)
    assert True in seen
