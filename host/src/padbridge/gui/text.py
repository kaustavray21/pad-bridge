"""What the window says. Pure functions, unit-tested without a display."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from padbridge.diagnostics.status import COMPONENTS
from padbridge.nearby import AVAILABLE, CONNECTED, NEW, Listed


def summary(snapshot: dict[str, Any] | None, service_active: bool) -> list[tuple[str, str, str]]:
    """(label, state, detail) rows for the diagnostics page."""
    if snapshot is None:
        state = "starting" if service_active else "stopped"
        return [("Host", state, "Start PadBridge to use the tablet")]
    rows = [("Host", "running", f"pid {snapshot.get('pid')}")]
    session = snapshot.get("session")
    if session:
        client = session.get("client") or {}
        name = client.get("name") or client.get("model", "?")
        rtt = session.get("rtt_ms")
        rtt_text = f" · {rtt:.1f} ms" if isinstance(rtt, (int, float)) else ""
        rows.append(("Tablet", "connected", f"{name} · {session.get('route', 'usb')}{rtt_text}"))
    else:
        rows.append(("Tablet", "waiting", "Plug it in over USB, or connect wirelessly"))
    for key in COMPONENTS:
        comp = (snapshot.get("components") or {}).get(key, {})
        rows.append((key.capitalize(), comp.get("state", "?"), comp.get("detail", "")))
    return rows


def wireless_subtitle(snapshot: dict[str, Any] | None, on: bool, port: int) -> str:
    """What the wireless switch says about itself."""
    if not on:
        return "Let paired devices connect over your local network"
    state = (snapshot or {}).get("wireless") or {}
    detail = state.get("detail", "")
    if state.get("state") == "ready":
        return f"On at {detail}. If a firewall is active, allow TCP port {port}"
    if state.get("state") == "failed":
        return f"Not working: {detail}"
    return detail or "On once PadBridge is running"


def last_seen(when: str | None, now: datetime) -> str:
    """ "Last seen today at 14:05", in the timezone of ``now``."""
    try:
        seen = datetime.fromisoformat(when or "").astimezone(now.tzinfo)
    except ValueError:
        return "Not seen yet"
    days = (now.date() - seen.date()).days
    if days <= 0:
        return f"Last seen today at {seen:%H:%M}"
    if days == 1:
        return "Last seen yesterday"
    if days < 7:
        return f"Last seen {days} days ago"
    return f"Last seen on {seen.day} {seen:%B %Y}"


def device_subtitle(device: Listed, now: datetime) -> str:
    if device.state == CONNECTED:
        parts = ["Connected", "Wi-Fi" if device.route == "wireless" else "USB"]
        if device.rtt_ms is not None:
            parts.append(f"{device.rtt_ms:.0f} ms")
        return " · ".join(parts)
    if device.state == AVAILABLE:
        return "Available"
    if device.state == NEW:
        return "Not paired yet"
    return last_seen(device.last_seen, now)


def spaced_code(code: str) -> str:
    return f"{code[:3]} {code[3:]}"


def search_hint(error: str, wireless_on: bool) -> tuple[str, str]:
    """Title and explanation while no new device is listed."""
    if error:
        return "The search does not work", f"{error}. USB still works."
    if not wireless_on:
        return "Nothing nearby", "Turn on Wireless in Settings to connect without a cable."
    return (
        "Nothing new nearby",
        "Open PadBridge on the device. Both must be on the same network; "
        "guest and office Wi-Fi often keep devices apart.",
    )
