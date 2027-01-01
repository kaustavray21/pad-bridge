"""``padbridge camera-setup``: the GNOME extension, and the command that needs a password."""

from __future__ import annotations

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
    "echo v4l2loopback | sudo tee /etc/modules-load.d/padbridge-camera.conf && "
    "sudo modprobe -r v4l2loopback; sudo modprobe v4l2loopback"
)


def install_extension(data_home: Path) -> Path:
    target = data_home / "gnome-shell" / "extensions" / UUID
    shutil.copytree(SOURCE, target, dirs_exist_ok=True)
    return target


def run() -> int:
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    print(f"GNOME extension: {install_extension(data_home)}")
    print("Log out and in once, so that GNOME finds it. Then switch it on:")
    enabled = shutil.which("gnome-extensions") is not None and (
        subprocess.run(["gnome-extensions", "enable", UUID], capture_output=True).returncode == 0
    )
    print("  it is on already" if enabled else f"  gnome-extensions enable {UUID}")
    if len(camera.devices()) < len(camera.NAMES):
        print("Cameras: run this once. Close apps that use a camera first.")
        print(f"  {COMMAND}")
    else:
        print("Cameras: ready")
    return 0
