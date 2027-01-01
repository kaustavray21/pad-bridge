"""`padbridge status`: human-readable host report."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from padbridge import PROTOCOL_MAJOR, PROTOCOL_MINOR, __version__
from padbridge.diagnostics.status import COMPONENTS
from padbridge.platform import try_lock


def host_running(lock_path: Path) -> bool:
    """True if a host holds the single-instance lock."""
    if not lock_path.exists():
        return False
    fd = os.open(lock_path, os.O_RDONLY)
    try:
        return not try_lock(fd)
    finally:
        os.close(fd)


def _duration(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m" if hours else f"{minutes}m {secs}s" if minutes else f"{secs}s"


def _row(label: str, state: str, detail: str = "") -> str:
    return f"{label:<11} {state:<12} {detail}".rstrip()


def format_report(
    snapshot: dict[str, Any] | None, *, running: bool, offline: dict[str, Any]
) -> str:
    header = f"PadBridge host {__version__} (protocol {PROTOCOL_MAJOR}.{PROTOCOL_MINOR})"
    if running and snapshot is None:
        return f"{header} — starting"
    if snapshot is None or not running:
        lines = [f"{header} — not running"]
        lines.append(_row("paired", str(offline.get("paired_tablets", 0)), "tablet key(s)"))
        lines.append(_row("adb", offline.get("adb", "unknown")))
        encoders = offline.get("encoders", {})
        if encoders:
            usable = [n for n, ok in encoders.items() if ok]
            lines.append(_row("encoders", "available", ", ".join(usable) or "none"))
        lines.append("Start the host with `padbridge run`.")
        return "\n".join(lines)

    lines = [f"{header} — running, pid {snapshot['pid']}, updated {snapshot['updated_at']}"]
    t = snapshot["transport"]
    if t["state"] == "ready":
        route = f"tablet tcp:{t['device_port']} -> host tcp:{t['host_port']}"
    else:
        route = t.get("detail") or ""
    lines.append(_row("transport", t["state"], route))
    w = snapshot.get("wireless") or {}
    lines.append(_row("wireless", w.get("state", "off"), w.get("detail", "")))
    s = snapshot.get("session")
    if s:
        rtt = f" · rtt {s['rtt_ms']:.1f} ms" if s.get("rtt_ms") is not None else ""
        uptime = _duration(s["connected_for_s"])
        lines.append(
            _row(
                "session",
                "connected",
                f"{s['key_id']} · {s['session_id'][:8]} · {s.get('route', 'usb')} · {uptime}{rtt}",
            )
        )
        c = s.get("client") or {}
        client = f"client {c.get('app_version', '?')} on {c.get('model', '?')}"
        lines.append(_row("", "", f"{client} (Android API {c.get('android_sdk', '?')})"))
    else:
        paired = snapshot.get("paired_tablets", 0)
        hint = "waiting for the tablet app" if paired else "no paired tablets; run `padbridge pair`"
        lines.append(_row("session", "none", hint))
    for index, device in enumerate(snapshot.get("devices") or []):
        here = bool(s) and s["key_id"] == device["key_id"]
        seen = "now" if here else (device.get("last_seen") or "never")[:16].replace("T", " ")
        label = "" if index else "paired"
        lines.append(_row(label, device["key_id"], f"{device['name'] or '?'} · last seen {seen}"))
    for key in COMPONENTS:
        comp = snapshot["components"].get(key, {})
        lines.append(_row(key, comp.get("state", "?"), comp.get("detail", "")))
    return "\n".join(lines)
