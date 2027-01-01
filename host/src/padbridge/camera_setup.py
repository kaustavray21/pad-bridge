"""``padbridge camera-setup``: the GNOME extension, and the command that needs a password."""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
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
    key = ["org.gnome.shell", "enabled-extensions"]
    try:
        answer = subprocess.run(["gsettings", "get", *key], capture_output=True, text=True)
        now = ast.literal_eval(answer.stdout.strip().removeprefix("@as "))
        if UUID in now:
            return True
        return subprocess.run(["gsettings", "set", *key, str([*now, UUID])]).returncode == 0
    except (OSError, ValueError, SyntaxError):
        return False


def run() -> int:
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    print(f"GNOME extension: {install_extension(data_home)}")
    print(f"  {'switched on' if enable_extension() else 'switch it on in the Extensions app'}")
    if len(camera.devices()) < len(camera.NAMES):
        print("Cameras: run this once:")
        print(f"  {COMMAND}")
    else:
        print("Cameras: ready")
    print("Then restart the PC, so that both are loaded.")
    return 0
