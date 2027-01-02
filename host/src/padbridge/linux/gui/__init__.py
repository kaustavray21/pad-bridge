"""Konkatter window (GTK4 + libadwaita): devices, settings, and diagnostics.

Run with `padbridge gui`; `padbridge desktop install` adds it to the app grid. GTK is only
imported by `main`, so everything in `text` works, and is tested, without a display.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

APP_ID = "local.padbridge.Host"
DESKTOP_FILE = Path.home() / ".local/share/applications/padbridge.desktop"
ICON = Path(__file__).parents[2] / "gui" / "icon.svg"
ICON_FILE = Path.home() / f".local/share/icons/hicolor/scalable/apps/{APP_ID}.svg"


def desktop_entry(python: str = sys.executable) -> str:
    return f"""[Desktop Entry]
Type=Application
Name=Konkatter
Comment=Use an Android device as a touch display
Exec={python} -m padbridge gui
Icon={APP_ID}
StartupWMClass={APP_ID}
Terminal=false
Categories=Utility;Settings;
"""


def install_desktop_entry() -> Path:
    DESKTOP_FILE.parent.mkdir(parents=True, exist_ok=True)
    ICON_FILE.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ICON, ICON_FILE)
    DESKTOP_FILE.write_text(desktop_entry())
    return DESKTOP_FILE


def main() -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw

    from padbridge.linux.gui.window import Window

    def activate(app: Adw.Application) -> None:
        (app.get_active_window() or Window(app)).present()  # a second start shows the first

    app = Adw.Application(application_id=APP_ID)
    app.connect("activate", activate)
    return app.run([sys.argv[0]])
