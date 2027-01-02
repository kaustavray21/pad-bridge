"""The parts that talk to the desktop, for the system Konkatter runs on.

Both sides offer the same names, so only this module asks which system it is.
"""

from __future__ import annotations

from padbridge.platform import WINDOWS

if WINDOWS:
    from padbridge.windows.backends import (
        Announcer,
        Ask,
        AudioOutput,
        LayoutMemory,
        SoundOutputs,
        SystemVolume,
        TextFinder,
        TouchInjector,
        VirtualDisplay,
        camera_app_on,
        camera_problem,
        capture_detail,
        desktop_warning,
        make_pipeline,
        physical_outputs,
        play_command,
        prepare_process,
        touch_detail,
        virtual_descriptions,
    )
else:
    from padbridge.audio import AudioOutput
    from padbridge.audio_outputs import SoundOutputs
    from padbridge.camera import problem as camera_problem
    from padbridge.camera_hub import app_is_on as camera_app_on
    from padbridge.capture.pipeline import make_pipeline, virtual_descriptions
    from padbridge.display.outputs import physical_outputs
    from padbridge.input.touch import TouchInjector
    from padbridge.linux.display.conflicts import desktop_warning
    from padbridge.linux.display.layout import LayoutMemory
    from padbridge.linux.display.manager import VirtualDisplay
    from padbridge.linux.ibus_focus import IBusTextFinder as TextFinder
    from padbridge.second_screen.session import pw_play_command as play_command
    from padbridge.transport.discovery import AvahiAnnouncer as Announcer
    from padbridge.transport.discovery import AvahiAsk as Ask
    from padbridge.volume import SystemVolume

    capture_detail = "PipeWire virtual monitor"
    touch_detail = "direct touch via Mutter RemoteDesktop"

    def prepare_process() -> None:
        pass


__all__ = [
    "Announcer",
    "Ask",
    "AudioOutput",
    "LayoutMemory",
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
