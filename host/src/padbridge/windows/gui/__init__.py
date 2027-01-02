"""Konkatter's window and tray icon on Windows (Qt). Run with ``padbridge gui``."""

from __future__ import annotations

import ctypes
import sys

APP_ID = "local.padbridge.Host"


def main(hidden: bool = False) -> int:
    from PySide6.QtCore import QLockFile
    from PySide6.QtGui import QFont, QIcon
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication, QStyleFactory

    from padbridge import platform
    from padbridge.windows.gui import theme, work

    # Its own taskbar button and icon, not Python's.
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Konkatter")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle(QStyleFactory.create("Fusion"))
    app.setFont(QFont("Segoe UI", 10))
    app.setWindowIcon(QIcon(str(theme.ICON)))

    state = platform.state_dir()
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = QLockFile(str(state / "window.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):  # a second start shows the first one's window
        other = QLocalSocket()
        other.connectToServer(APP_ID)
        other.waitForConnected(1000)
        return 0
    QLocalServer.removeServer(APP_ID)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(APP_ID)

    theme.install(app)
    work.prepare()
    from padbridge.windows.gui.tray import Tray
    from padbridge.windows.gui.window import Window

    window = Window()
    tray = Tray(app, window)
    server.newConnection.connect(lambda: (server.nextPendingConnection().close(), tray.open()))
    tray.show()
    tray.start_host()
    if not hidden:
        tray.open()
    code = app.exec()
    lock.unlock()
    return code
