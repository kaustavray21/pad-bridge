"""GNOME Shell extensions known to break the virtual monitor's picture."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

log = logging.getLogger("padbridge.display")

# Its deform effect leaves only fragments of a moving window in Mutter's virtual-monitor
# stream. Reproduced in an isolated GNOME 49 with the extension as the only variable.
WOBBLY_WINDOWS = "compiz-windows-effect@hermes83.github.com"
STATE_ACTIVE = 1


def _extension_info(uuid: str) -> dict[str, Any]:
    from gi.repository import Gio, GLib

    # Ask the Shell rather than GSettings: it knows whether the extension really is active.
    return (
        Gio.bus_get_sync(Gio.BusType.SESSION, None)
        .call_sync(
            "org.gnome.Shell", "/org/gnome/Shell",
            "org.gnome.Shell.Extensions", "GetExtensionInfo",
            GLib.Variant("(s)", (uuid,)), None, 0, 1000, None,
        )
        .unpack()[0]
    )  # fmt: skip


def desktop_warning(get_info: Callable[[str], dict[str, Any]] = _extension_info) -> str:
    """What to tell the user about a conflicting extension, or "" if there is none."""
    try:
        active = get_info(WOBBLY_WINDOWS).get("state") == STATE_ACTIVE
    except Exception as exc:  # no Shell to ask: never a reason to fail the display
        log.debug("extension query failed", extra={"fields": {"detail": str(exc)}})
        return ""
    if not active:
        return ""
    return (
        "wobbly windows hides windows while they are dragged; "
        f"run: gnome-extensions disable {WOBBLY_WINDOWS}"
    )
