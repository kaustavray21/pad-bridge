"""The main window: a sidebar of pages, which shrinks to icons on small windows."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QIcon
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from padbridge.config import ConfigError, save_settings
from padbridge.gui.state import HostState, read_state
from padbridge.gui.text import restart_needed
from padbridge.windows import service
from padbridge.windows.gui import frame, theme
from padbridge.windows.gui import widgets as w
from padbridge.windows.gui.pages import (
    DevicesPage,
    DiagnosticsPage,
    DisplayPage,
    SettingsPage,
    SoundPage,
)
from padbridge.windows.gui.work import Poller, in_background

PAGES = (
    ("Devices", w.TABLET, DevicesPage),
    ("Display", w.SCREEN, DisplayPage),
    ("Sound", w.SPEAKER, SoundPage),
    ("Settings", w.SETTINGS, SettingsPage),
    ("Diagnostics", w.PULSE, DiagnosticsPage),
)
NARROW = 720


class Window(QMainWindow):
    def __init__(self, read: Callable[[], HostState] = read_state) -> None:
        super().__init__()
        self.setWindowTitle("PadBridge")
        self.setWindowIcon(QIcon(str(theme.ICON)))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.resize(980, 700)
        self.setMinimumSize(480, 420)
        self.quitting = False
        self.state = HostState()
        self.on_state: Callable[[HostState], None] = lambda _state: None

        self._side = QFrame(objectName="side")
        side = QVBoxLayout(self._side)
        side.setContentsMargins(8, 8, 8, 12)
        side.setSpacing(4)
        head = QHBoxLayout(spacing=12)
        head.setContentsMargins(8, 4, 0, 12)
        logo = QSvgWidget(str(theme.ICON))
        logo.setFixedSize(24, 24)
        self._brand = w.label("PadBridge", "brand")
        head.addWidget(logo)
        head.addWidget(self._brand, 1)
        side.addLayout(head)
        self._stack = QStackedWidget()
        self._group = QButtonGroup(self, exclusive=True)
        self._pages: list[Any] = []
        self._icons: list[tuple[w.Glyph, str]] = []
        self._labels: list[QWidget] = [self._brand]
        for index, (title, glyph, make) in enumerate(PAGES):
            page = make(self)
            self._pages.append(page)
            self._stack.addWidget(page)
            side.addWidget(self._nav(index, title, glyph))
        side.addStretch(1)
        self._marker = w.Marker(self._side)
        self._dot, self._status = w.Dot(), w.Elided("dim")
        self._labels.append(self._status)
        foot = QHBoxLayout(spacing=10)
        foot.setContentsMargins(14, 0, 8, 0)
        foot.addWidget(self._dot)
        foot.addWidget(self._status, 1)
        side.addLayout(foot)

        content = QWidget(objectName="content")
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self._banner = QFrame(objectName="banner")
        line = QHBoxLayout(self._banner)
        line.setContentsMargins(16, 10, 10, 10)
        self._banner_text = w.label("", wrap=True)
        self._banner_button = w.button("Restart", self._restart, "primary")
        line.addWidget(self._banner_text, 1)
        line.addWidget(self._banner_button)
        holder = QVBoxLayout()
        holder.setContentsMargins(24, 16, 24, 0)
        holder.addWidget(self._banner)
        self._banner.hide()
        column.addLayout(holder)
        column.addWidget(self._stack, 1)
        whole = QWidget(objectName="whole")
        row = QHBoxLayout(whole)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._side)
        row.addWidget(content, 1)
        self.setCentralWidget(whole)
        self._toast = w.Toast(content)
        self.restarting = False
        self.show_page("Devices")
        self._fit()
        content.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        content.setFocus()
        theme.current().changed.connect(self._dress)
        self._dress()
        self._poller = Poller(self.show_state, read)
        self._poller.start()

    def focusNextPrevChild(self, forward: bool) -> bool:
        """The Tab key must not reach something below the edge of the page."""
        moved = super().focusNextPrevChild(forward)
        now, page = QApplication.focusWidget(), self._stack.currentWidget()
        if moved and now is not None and page.widget().isAncestorOf(now):
            page.ensureWidgetVisible(now, 0, 40)
        return moved

    def _dress(self) -> None:
        look = theme.current()
        if not frame.dress(int(self.winId()), look.dark, look.mica) and look.mica:
            look.without_mica()

    def _nav(self, index: int, title: str, glyph: str) -> QPushButton:
        made = QPushButton(objectName="nav", checkable=True)
        made.setFixedHeight(36)
        made.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        made.setAccessibleName(title)
        line = QHBoxLayout(made)
        line.setContentsMargins(10, 0, 8, 0)
        line.setSpacing(12)
        text = w.label(title)
        text.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        icon = w.Glyph(glyph, 16)
        self._icons.append((icon, glyph))
        line.addWidget(icon)
        line.addWidget(text, 1)
        self._labels.append(text)
        self._group.addButton(made, index)
        made.clicked.connect(lambda *_: self.show_page(title))
        return made

    def show_page(self, title: str) -> None:
        index = [p[0] for p in PAGES].index(title)
        self._group.button(index).setChecked(True)
        if index != self._stack.currentIndex():
            self._stack.setCurrentIndex(index)
            self._pages[index].show_state(self.state)
            self._pages[index].appear()
        for at, (icon, glyph) in enumerate(self._icons):
            icon.set(glyph, "accent" if at == index else "text")
        self._marker.go(self._group.button(index), slide=True)

    def _fit(self) -> None:
        narrow = self.width() < NARROW
        self._side.setFixedWidth(60 if narrow else 220)
        for text in self._labels:
            text.setVisible(not narrow)
        for (title, _, _), nav in zip(PAGES, self._group.buttons(), strict=True):
            nav.setToolTip(title if narrow else "")

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._fit()
        self._toast.place()
        self._place_marker()

    def changeEvent(self, event: Any) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and self.isMinimized():
            self._pages[0].end_search()  # a minimised page is not hidden, as Qt sees it

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        self._place_marker()

    def _place_marker(self) -> None:
        self._side.layout().activate()
        self._marker.go(self._group.checkedButton(), slide=False)

    def closeEvent(self, event: Any) -> None:
        """Closing leaves the tray icon; "Quit" there ends everything."""
        if self.quitting:
            self._poller.stop()
            event.accept()
        else:
            event.ignore()
            self.hide()

    def show_state(self, state: HostState) -> None:
        self.state = state
        session = (state.snapshot or {}).get("session")
        connected = bool(session)
        client = (session or {}).get("client") or {}
        name = client.get("name") or client.get("model") or "Connected"
        self._dot.set("good" if connected else "accent" if state.active else "bad")
        status = name if connected else "Ready" if state.active else "Stopped"
        self._status.say(status)
        self._dot.setToolTip(status)
        self._show_banner(state)
        self._pages[self._stack.currentIndex()].show_state(state)  # others when they open
        self.on_state(state)

    def _show_banner(self, state: HostState) -> None:
        if state.config_error:
            self._banner_text.setText(f"Settings: {state.config_error}")
        else:
            self._banner_text.setText("Restart PadBridge to use the new settings")
        self._banner_button.setVisible(not state.config_error and state.active)
        needed = restart_needed(state.snapshot, state.config) and not self.restarting
        self._banner.setVisible(bool(state.config_error) or needed)

    def _restart(self) -> None:
        self.restarting = True
        self._banner.hide()

        def work() -> str:
            service.restart()
            return ""

        def then() -> None:
            self.restarting = False

        self.background(work, "PadBridge restarted", then)

    def start_stop(self, start: bool) -> None:
        def work() -> str:
            (service.start if start else service.stop)()
            return ""

        self.background(work, "PadBridge started" if start else "PadBridge stopped")

    def save(self, changes: dict[str, str | int]) -> None:
        """Save settings, which the host reads when it starts."""
        try:
            save_settings(changes)
        except (ConfigError, OSError) as exc:
            self.notify_user(f"Not saved: {exc}")
        self.poll()

    def poll(self) -> None:
        self._poller.poll()

    def background(
        self, work: Callable[[], str], done: str, then: Callable[[], object] = lambda: None
    ) -> None:
        """Run ``work``, which returns "" or what went wrong, and tell the user."""

        def finish(problem: str) -> None:
            then()
            self.notify_user(f"Failed: {problem}" if problem else done)

        in_background(work, finish)

    def notify_user(self, text: str) -> None:
        self._toast.say(text[:200])
        self.poll()
