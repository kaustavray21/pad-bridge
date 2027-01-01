"""``padbridge viewer`` on Windows: the same pipe protocol as mirror.viewer, drawn with Qt.

The graphics card decodes and scales each picture to the size of the window, black borders
included, so drawing it is a plain copy.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from typing import Any

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QWidget

from padbridge.mirror.viewer import (
    BAR_ZONE_PX,
    EXIT_DISPLAY_GONE,
    NAV_SHORTCUTS,
    TITLE,
    emit,
    emit_input,
    read_units,
    to_picture,
)
from padbridge.windows import screens

BUTTONS = {
    Qt.MouseButton.LeftButton: 1,
    Qt.MouseButton.MiddleButton: 2,
    Qt.MouseButton.RightButton: 3,
    Qt.MouseButton.BackButton: 8,
    Qt.MouseButton.ForwardButton: 9,
}
K = Qt.Key
# Qt's keys by the names that second_screen.input knows (GDK's).
KEY_NAMES = {
    K.Key_Return: "Return", K.Key_Enter: "KP_Enter", K.Key_Backspace: "BackSpace",
    K.Key_Delete: "Delete", K.Key_Tab: "Tab", K.Key_Backtab: "ISO_Left_Tab",
    K.Key_Escape: "Escape", K.Key_Left: "Left", K.Key_Right: "Right", K.Key_Up: "Up",
    K.Key_Down: "Down", K.Key_Home: "Home", K.Key_End: "End", K.Key_PageUp: "Page_Up",
    K.Key_PageDown: "Page_Down", K.Key_Insert: "Insert", K.Key_Space: "space",
    K.Key_Minus: "minus", K.Key_Equal: "equal", K.Key_BracketLeft: "bracketleft",
    K.Key_BracketRight: "bracketright", K.Key_Backslash: "backslash",
    K.Key_Semicolon: "semicolon", K.Key_Apostrophe: "apostrophe", K.Key_Slash: "slash",
    K.Key_Comma: "comma", K.Key_Period: "period", K.Key_QuoteLeft: "grave",
    K.Key_Menu: "Menu", K.Key_Back: "XF86Back", K.Key_Forward: "XF86Forward",
    K.Key_VolumeUp: "XF86AudioRaiseVolume", K.Key_VolumeDown: "XF86AudioLowerVolume",
    K.Key_VolumeMute: "XF86AudioMute", K.Key_MediaPlay: "XF86AudioPlay",
    K.Key_MediaTogglePlayPause: "XF86AudioPlay", K.Key_MediaNext: "XF86AudioNext",
    K.Key_MediaPrevious: "XF86AudioPrev",
}  # fmt: skip
WAITING = "Waiting for the tablet's picture"
NAV_GLYPHS = (
    ("back", "\ue72b", "Back"),
    ("home", "\ue80f", "Home"),
    ("recents", "\ue7c4", "Recent apps"),
    ("forward", "\ue72a", "Forward"),
)


def key_name(key: int) -> str:
    if K.Key_A <= key <= K.Key_Z or K.Key_0 <= key <= K.Key_9:
        return chr(key).lower()
    if K.Key_F1 <= key <= K.Key_F12:
        return f"F{key - K.Key_F1 + 1}"
    return KEY_NAMES.get(K(key), "") if key in K else ""


def pipeline_description(decoder: str, width: int, height: int) -> str:
    caps = "video/x-h264,stream-format=byte-stream,alignment=au"
    size = f"format=BGRx,width={width},height={height},pixel-aspect-ratio=1/1"
    gpu = f"d3d11h264dec name=dec ! d3d11convert add-borders=true ! \
video/x-raw(memory:D3D11Memory),{size} ! d3d11download"
    cpu = f"avdec_h264 name=dec ! videoconvertscale add-borders=true ! video/x-raw,{size}"
    return (
        f"appsrc name=src is-live=true do-timestamp=true format=time caps={caps} "
        f"! h264parse ! {gpu if decoder == 'gpu' else cpu} "
        "! appsink name=sink sync=false emit-signals=true max-buffers=1 drop=true"
    )


class Picture(QWidget):
    frame = Signal()
    failed = Signal(int, str)

    def __init__(self, interactive: bool) -> None:
        super().__init__()
        self.interactive = interactive  # event() already runs during the next lines
        self.setWindowTitle(TITLE)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.video = (0, 0)
        self._image: QImage | None = None
        self._latest: tuple[bytes, int, int] | None = None
        self._last_move = 0.0
        # A mirror hides the cursor; the second screen needs it, since Android draws none.
        shape = Qt.CursorShape.ArrowCursor if interactive else Qt.CursorShape.BlankCursor
        self.setCursor(shape)
        self.setMouseTracking(interactive)
        self.frame.connect(self._take)
        self.bar = NavBar(self) if interactive else None

    def offer(self, data: bytes, width: int, height: int) -> None:
        """From GStreamer's thread. Only the newest picture is worth drawing."""
        waiting = self._latest is not None
        self._latest = (data, width, height)
        if not waiting:
            self.frame.emit()

    def _take(self) -> None:
        latest, self._latest = self._latest, None
        if latest is not None:
            data, width, height = latest
            self._image = QImage(data, width, height, width * 4, QImage.Format.Format_RGB32)
            self._bytes = data  # QImage does not keep it alive
            self.update()

    def paintEvent(self, _event: Any) -> None:
        painter = QPainter(self)
        if self._image is None:
            painter.fillRect(self.rect(), QColor("black"))
            painter.setPen(QColor("#9A9A9A"))
            painter.setFont(QFont("Segoe UI", 16))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, WAITING)
        else:
            painter.drawImage(self.rect(), self._image)

    def _where(self, point: Any) -> dict[str, float]:
        x, y = to_picture(point.x(), point.y(), (self.width(), self.height()), self.video)
        return {"x": round(x, 5), "y": round(y, 5)}

    def mouseMoveEvent(self, event: Any) -> None:
        if self.bar is not None:
            self.bar.follow(event.position().y())
        now = time.monotonic()
        if self.interactive and now - self._last_move >= 0.008:
            self._last_move = now
            emit_input({"t": "move"} | self._where(event.position()))

    def _on_button(self, event: Any, down: bool) -> None:
        number = BUTTONS.get(event.button())
        if self.interactive and number is not None:
            where = self._where(event.position())
            emit_input({"t": "button", "b": number, "down": down} | where)

    def mousePressEvent(self, event: Any) -> None:
        self._on_button(event, True)

    def mouseDoubleClickEvent(self, event: Any) -> None:
        self._on_button(event, True)  # Qt sends this instead of the second press

    def mouseReleaseEvent(self, event: Any) -> None:
        self._on_button(event, False)

    def wheelEvent(self, event: Any) -> None:
        if self.interactive:
            delta = event.angleDelta()
            dx, dy = round(-delta.x() / 120, 3), round(-delta.y() / 120, 3)
            emit_input({"t": "scroll", "dx": dx, "dy": dy})

    def event(self, event: Any) -> bool:
        # Before Qt's own handling, which would take Tab for moving the focus.
        if self.interactive and event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            self._on_key(event, event.type() == QEvent.Type.KeyPress)
            return True
        return super().event(event)

    def _on_key(self, event: Any, down: bool) -> None:
        if not down and event.isAutoRepeat():
            return
        mods, name = event.modifiers(), key_name(event.key())
        flag = Qt.KeyboardModifier
        alt, ctrl = bool(mods & flag.AltModifier), bool(mods & flag.ControlModifier)
        text = event.text()
        if alt and not ctrl and name in NAV_SHORTCUTS:
            if down:
                emit_input({"t": "nav", "a": NAV_SHORTCUTS[name]})
            return
        printable = len(text) == 1 and text.isprintable()
        if alt and ctrl and printable:
            alt = ctrl = False  # AltGr typed a character
        emit_input({
            "t": "key", "down": down, "name": name, "text": text if printable else "",
            "ctrl": ctrl, "alt": alt, "shift": bool(mods & flag.ShiftModifier),
            "super": bool(mods & flag.MetaModifier),
        })  # fmt: skip


class NavBar(QWidget):
    """Back, Home, Recent apps, Forward: Android shows no navigation bar on this display."""

    def __init__(self, parent: Picture) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(
            "NavBar { background: rgba(32, 33, 36, 225); border-radius: 26px; }"
            "QPushButton { color: white; border: none; border-radius: 18px; padding: 9px 16px;"
            " font: 14px 'Segoe UI', 'Segoe Fluent Icons', 'Segoe MDL2 Assets'; }"
            "QPushButton:hover { background: rgba(255, 255, 255, 38); }"
            "QPushButton:pressed { background: rgba(255, 255, 255, 64); }"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 8, 8, 8)
        row.setSpacing(4)
        for action, glyph, label in NAV_GLYPHS:
            button = QPushButton(f"{glyph}   {label}")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, a=action: emit_input({"t": "nav", "a": a}))
            row.addWidget(button)
        self._hide = QTimer(self, singleShot=True, interval=1500)
        self._hide.timeout.connect(self.hide)
        self.hide()

    def follow(self, y: float) -> None:
        parent = self.parentWidget()
        if y >= parent.height() - BAR_ZONE_PX:
            self._hide.stop()
            if not self.isVisible():
                self.adjustSize()
                left = (parent.width() - self.width()) // 2
                self.move(QPoint(left, parent.height() - self.height() - 18))
                self.show()
        elif self.isVisible() and not self._hide.isActive():
            self._hide.start()


def run(monitor_id: str, prefer: str = "auto", interactive: bool = False) -> int:
    try:
        return _run(monitor_id, prefer, interactive)
    except Exception as exc:  # the host reads what went wrong from stdout
        emit(f"error {type(exc).__name__}: {exc}".splitlines()[0])
        raise


def _run(monitor_id: str, prefer: str, interactive: bool) -> int:
    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Segoe UI", 10))

    def find() -> screens.Screen | None:
        return next((s for s in screens.screens() if s.device == monitor_id and s.attached), None)

    target = find()
    if target is None:
        emit(f"error display {monitor_id} not found")
        return EXIT_DISPLAY_GONE

    window = Picture(interactive)
    size = (target.width, target.height)
    result = {"code": 0, "shown": False}
    settle = QTimer(singleShot=True, interval=500)

    def quit_with(code: int, line: str = "") -> None:
        if line:
            emit(line)
        result["code"] = code
        app.quit()

    def place() -> None:
        """Windows moves windows when displays come and go, so this runs after every change."""
        screen = find()
        if screen is None:
            quit_with(EXIT_DISPLAY_GONE, f"error display {monitor_id} disconnected")
            return
        if (screen.width, screen.height) != size:
            quit_with(1)  # started again at the new size
            return
        for candidate in QGuiApplication.screens():
            if candidate.geometry().topLeft() == QPoint(screen.x, screen.y):
                area = QRect(candidate.geometry())
                if window.geometry() != area or not window.isVisible():
                    window.setScreen(candidate)
                    window.setGeometry(area)
                    window.show()
                handle = int(window.winId())
                screens.cover(handle, screen)
                screens.bring_to_front(handle)
                emit(f"monitor {screens.display_of(handle)}")
                return
        settle.start(500)  # Qt has not seen the change yet

    settle.timeout.connect(place)

    # The window comes first: loading the decoder takes a second, and far longer on a busy PC.
    place()
    if result["code"]:
        return int(result["code"])
    app.processEvents()

    from padbridge.display.consumer import _gst

    Gst = _gst()
    gpu = prefer != "cpu" and Gst.ElementFactory.find("d3d11h264dec") is not None
    pipeline = Gst.parse_launch(pipeline_description("gpu" if gpu else "cpu", *size))
    source, sink = pipeline.get_by_name("src"), pipeline.get_by_name("sink")
    window.failed.connect(quit_with)

    def on_decoded(_pad: Any, info: Any) -> Any:
        event = info.get_event()
        if event.type == Gst.EventType.CAPS:
            caps = event.parse_caps().get_structure(0)
            window.video = (caps.get_value("width"), caps.get_value("height"))
        return Gst.PadProbeReturn.OK

    pad = pipeline.get_by_name("dec").get_static_pad("src")
    pad.add_probe(Gst.PadProbeType.EVENT_DOWNSTREAM, on_decoded)

    def on_sample(appsink: Any) -> Any:
        sample = appsink.emit("pull-sample")
        buffer = sample.get_buffer()
        window.offer(buffer.extract_dup(0, buffer.get_size()), *size)
        if not result["shown"]:
            result["shown"] = True
            emit("showing {}x{}".format(*window.video))
        return Gst.FlowReturn.OK

    sink.connect("new-sample", on_sample)

    def watch(screen: Any) -> None:
        screen.geometryChanged.connect(lambda *_: settle.start())

    for screen in app.screens():
        watch(screen)
    app.screenAdded.connect(lambda s: (watch(s), settle.start()))
    app.screenRemoved.connect(lambda *_: settle.start())

    def poll_bus() -> None:
        message = pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR)
        if message is not None:
            quit_with(1, f"error {message.parse_error()[0].message}")

    bus = QTimer(interval=200)
    bus.timeout.connect(poll_bus)
    bus.start()

    def feed() -> None:
        try:
            stdin = os.fdopen(sys.stdin.fileno(), "rb", buffering=0, closefd=False)
            for unit in read_units(stdin):
                source.emit("push-buffer", Gst.Buffer.new_wrapped(unit))
        except (ValueError, OSError) as exc:
            window.failed.emit(1, f"error input: {exc}")
            return
        window.failed.emit(0, "")  # the host closed the pipe: the mirror ended

    pipeline.set_state(Gst.State.PLAYING)
    threading.Thread(target=feed, name="mirror-feed", daemon=True).start()
    emit("ready")
    try:
        app.exec()
    finally:
        pipeline.set_state(Gst.State.NULL)
        window.hide()
    return int(result["code"])
