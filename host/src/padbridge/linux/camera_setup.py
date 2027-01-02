"""``padbridge camera-setup``: the GNOME extension, and the command that needs a password."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from padbridge import camera

UUID = "windows@padbridge.local"
SOURCE = Path(__file__).parent / "gnome" / UUID
OPTIONS = (
    "options v4l2loopback devices=2 video_nr=10,11 "
    f'card_label="{camera.NAMES["auto"]},{camera.NAMES["tablet"]}" exclusive_caps=1,1'
)
COMMAND = (
    f"echo '{OPTIONS}' | sudo tee /etc/modprobe.d/padbridge-camera.conf && "
    "echo v4l2loopback | sudo tee /etc/modules-load.d/padbridge-camera.conf"
)


def install_extension(data_home: Path) -> Path:
    target = data_home / "gnome-shell" / "extensions" / UUID
    shutil.copytree(SOURCE, target, dirs_exist_ok=True)
    return target


def enable_extension() -> bool:
    """GNOME only knows a new extension after the next login, so it is put on its list here."""
    try:
        from gi.repository import Gio

        settings = Gio.Settings.new(
            "org.gnome.shell"
        )  # not the gsettings tool: PATH may have another
    except ImportError:
        return False
    now = settings.get_strv("enabled-extensions")
    if UUID not in now:
        settings.set_strv("enabled-extensions", [*now, UUID])
        Gio.Settings.sync()
    return UUID in settings.get_strv("enabled-extensions")


def run() -> int:
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    print(f"GNOME extension: {install_extension(data_home)}")
    print(f"  {'switched on' if enable_extension() else 'switch it on in the Extensions app'}")
    if len(camera.devices()) < len(camera.NAMES):
        print("Cameras: run this once:")
        print(f"  {COMMAND}")
    elif camera.old_names():
        print("Cameras: ready, with their old names. For the new ones, run this once and restart:")
        print(f"  {COMMAND}")
    else:
        print("Cameras: ready")
    print("Restart the PC after the first setup, so that both are loaded.")
    return 0
