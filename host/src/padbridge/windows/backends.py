"""The Windows side of padbridge.backends."""

from __future__ import annotations

from padbridge.windows.camera_setup import problem as camera_problem
from padbridge.windows.camera_users import app_is_on as camera_app_on
from padbridge.windows.capture import make_pipeline, virtual_descriptions
from padbridge.windows.display import VirtualDisplay, leftover, physical_outputs
from padbridge.windows.network import Announcer, Ask, NearbyBrowser
from padbridge.windows.screens import be_dpi_aware
from padbridge.windows.sound import AudioOutput, SoundOutputs, SystemVolume, play_command
from padbridge.windows.text_focus import UiaTextFinder as TextFinder
from padbridge.windows.touch import TouchInjector

touch_detail = "direct touch"
capture_detail = "virtual monitor"


def LayoutMemory(_path: object) -> None:  # named like the Linux class
    """Windows remembers arrangements itself; display.Place keeps the position."""


def desktop_warning() -> str:
    return ""


def prepare_process() -> None:
    be_dpi_aware()
    leftover.remove()  # of a PadBridge that ended while the PC was locked


__all__ = [
    "Announcer",
    "Ask",
    "AudioOutput",
    "LayoutMemory",
    "NearbyBrowser",
    "SoundOutputs",
    "SystemVolume",
    "TextFinder",
    "TouchInjector",
    "VirtualDisplay",
    "camera_app_on",
    "camera_problem",
    "capture_detail",
    "desktop_warning",
    "make_pipeline",
    "physical_outputs",
    "play_command",
    "prepare_process",
    "touch_detail",
    "virtual_descriptions",
]
