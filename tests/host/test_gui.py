from datetime import UTC, datetime, timedelta, timezone

import pytest
from padbridge.gui import desktop_entry
from padbridge.gui.text import (
    device_subtitle,
    last_seen,
    search_hint,
    spaced_code,
    summary,
    wireless_subtitle,
)
from padbridge.nearby import AVAILABLE, CONNECTED, NEW, OFFLINE, Listed


def test_summary_when_stopped_and_running():
    assert summary(None, False)[0] == ("Host", "stopped", "Start PadBridge to use the tablet")
    snap = {"pid": 7, "session": {"client": {"model": "OPD2305"}, "rtt_ms": 6.0},
            "components": {"display": {"state": "ok", "detail": "Meta-0"}}}  # fmt: skip
    rows = summary(snap, True)
    assert rows[1] == ("Tablet", "connected", "OPD2305 · usb · 6.0 ms")
    assert ("Display", "ok", "Meta-0") in rows and len(rows) == 6


def test_desktop_entry_launches_gui():
    text = desktop_entry("/venv/bin/python")
    assert "Exec=/venv/bin/python -m padbridge gui" in text and "Name=PadBridge" in text


def test_wireless_subtitle():
    ready = {"wireless": {"state": "ready", "detail": "192.168.1.4:27201"}}
    assert "local network" in wireless_subtitle(ready, False, 27201)
    assert "192.168.1.4:27201" in wireless_subtitle(ready, True, 27201)
    failed = {"wireless": {"state": "failed", "detail": "port in use"}}
    assert wireless_subtitle(failed, True, 27201) == "Not working: port in use"
    assert "running" in wireless_subtitle(None, True, 27201)


NOW = datetime(2026, 12, 31, 1, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))


@pytest.mark.parametrize(
    ("when", "text"),
    [
        (NOW - timedelta(minutes=5), "Last seen today at 00:55"),
        (NOW - timedelta(hours=2), "Last seen yesterday"),  # by the local calendar, not 24 h
        (NOW - timedelta(days=3), "Last seen 3 days ago"),
        (NOW - timedelta(days=60), "Last seen on 1 November 2026"),
        (NOW + timedelta(days=1), "Last seen today at 01:00"),  # the clock was changed
    ],
)
def test_last_seen_is_in_local_time(when, text):
    assert last_seen(when.astimezone(UTC).isoformat(), NOW) == text


def test_unknown_last_seen():
    assert last_seen(None, NOW) == last_seen("soon", NOW) == "Not seen yet"


def test_every_state_has_a_plain_description():
    here = Listed(CONNECTED, "Tab", route="wireless", rtt_ms=9.2)
    assert device_subtitle(here, NOW) == "Connected · Wi-Fi · 9 ms"
    assert device_subtitle(Listed(CONNECTED, "Tab", route="usb"), NOW) == "Connected · USB"
    assert device_subtitle(Listed(AVAILABLE, "Tab"), NOW) == "Available"
    assert device_subtitle(Listed(NEW, "Tab"), NOW) == "Not paired yet"
    assert device_subtitle(Listed(OFFLINE, "Tab"), NOW) == "Not seen yet"
    assert spaced_code("012345") == "012 345"


def test_the_empty_search_says_what_to_check():
    assert "USB still works" in search_hint("no Avahi", True)[1]
    assert "Turn on Wireless" in search_hint("", False)[1]
    assert "same network" in search_hint("", True)[1]
