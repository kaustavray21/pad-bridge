"""The tray icon. It starts the host, and starts it again after a crash."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from padbridge.gui.state import HostState
from padbridge.gui.text import display_status
from padbridge.windows import service
from padbridge.windows.gui import theme
from padbridge.windows.gui.window import Window
from padbridge.windows.gui.work import in_background

CRASHES, WITHIN_SECONDS = 3, 120.0


class Tray(QSystemTrayIcon):
    def __init__(self, app: QApplication, window: Window) -> None:
        super().__init__(QIcon(str(theme.ICON)), app)
        self._app, self._window = app, window
        self._wanted = False  # the host should run
        self._starting = False
        self._starts: list[float] = []
        self._told = False
        self._menu = QMenu()
        # Round corners show what is behind the menu.
        self._menu.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self._menu.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint)
        self._menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._status = self._menu.addAction("PadBridge")
        self._status.setEnabled(False)
        self._menu.addSeparator()
        self._menu.addAction("Open PadBridge", self.open)
        self._switch = self._menu.addAction("Stop", self._start_stop)
        self._menu.addSeparator()
        self._menu.addAction("Quit", self.quit)
        self.setContextMenu(self._menu)
        self.setToolTip("PadBridge")
        self.activated.connect(self._on_activated)
        window.on_state = self.show_state
        start_stop = window.start_stop

        def follow(start: bool) -> None:
            self._wanted = start
            self._starts.clear()
            start_stop(start)

        window.start_stop = follow

    def open(self) -> None:
        self._window.showNormal()
        self._window.raise_()
        self._window.activateWindow()

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (self.ActivationReason.Trigger, self.ActivationReason.DoubleClick):
            self.open()

    def start_host(self) -> None:
        self._wanted = True
        self._starting = True
        self._starts.append(time.monotonic())

        def work() -> str:
            service.start()
            return ""

        def done(problem: str) -> None:
            self._starting = False
            if problem:
                self._window.notify_user(f"PadBridge did not start: {problem}")
            self._window.poll()

        in_background(work, done)

    def show_state(self, state: HostState) -> None:
        title, _ = display_status(state.snapshot, state.active)
        self._status.setText(title)
        self.setToolTip(f"PadBridge\n{title}")
        self._switch.setText("Stop" if state.active else "Start")
        if state.active or self._starting or not self._wanted:
            return
        if self._window.restarting:
            return
        now = time.monotonic()
        self._starts = [t for t in self._starts if now - t < WITHIN_SECONDS]
        if len(self._starts) < CRASHES:
            self.start_host()
        elif not self._told:
            self._told = True
            self.showMessage("PadBridge stopped", "Open Diagnostics to see why.")

    def _start_stop(self) -> None:
        self._window.start_stop(not self._window.state.active)

    def quit(self) -> None:
        self._wanted = False
        self._status.setText("Stopping")

        def done(_problem: str) -> None:
            self._window.quitting = True
            self._window.close()
            self.hide()
            self._app.quit()

        in_background(lambda: service.stop() or "", done)
