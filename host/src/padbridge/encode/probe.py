"""Find which H.264 encoders GStreamer can actually instantiate."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable

# Preference order for `encoder = "auto"`: VA-API hardware first, then software.
ENCODER_PREFERENCE = ("vah264enc", "x264enc", "openh264enc")


def _gst_available() -> Callable[[str], bool] | None:
    try:
        import gi

        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
    except (ImportError, ValueError):
        return None
    Gst.init(None)
    return lambda name: Gst.ElementFactory.find(name) is not None


def _gst_inspect(name: str) -> bool:
    if not shutil.which("gst-inspect-1.0"):
        return False
    proc = subprocess.run(
        ["gst-inspect-1.0", "--exists", name], capture_output=True, timeout=10, check=False
    )
    return proc.returncode == 0


def probe_encoders(available: Callable[[str], bool] | None = None) -> dict[str, bool]:
    check = available or _gst_available() or _gst_inspect
    return {name: bool(check(name)) for name in ENCODER_PREFERENCE}


def choose_encoder(preference: str, probed: dict[str, bool]) -> str | None:
    """The encoder that would be used for `preference`, or None if it is unavailable."""
    if preference == "auto":
        return next((name for name in ENCODER_PREFERENCE if probed.get(name)), None)
    return preference if probed.get(preference) else None
