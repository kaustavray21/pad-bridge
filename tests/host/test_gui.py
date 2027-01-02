from datetime import UTC, datetime, timedelta, timezone

import pytest
from padbridge.config import Config, VideoConfig, with_overrides
from padbridge.gui import state
from padbridge.gui.choices import QUALITIES, RATES, SIZES, position, with_current
from padbridge.gui.text import (
    device_subtitle,
    display_status,
    last_seen,
    restart_needed,
    search_hint,
    spaced_code,
    summary,
    wireless_subtitle,
)
from padbridge.linux import gui as linux_gui
from padbridge.linux.gui import desktop_entry
from padbridge.nearby import AVAILABLE, CONNECTED, NEW, OFFLINE, Listed
from padbridge.search import FINISHED, IDLE, SEARCHING


def test_summary_when_stopped_and_running():
    assert summary(None, False)[0] == ("Host", "stopped", "Start Konkatter to use the tablet")
    snap = {"pid": 7, "session": {"client": {"model": "OPD2305"}, "rtt_ms": 6.0},
            "components": {"display": {"state": "ok", "detail": "Meta-0"}}}  # fmt: skip
    rows = summary(snap, True)
    assert rows[1] == ("Tablet", "connected", "OPD2305 · usb · 6.0 ms")
    assert ("Display", "ok", "Meta-0") in rows and len(rows) == 6


def test_desktop_entry_launches_gui():
    text = desktop_entry("/venv/bin/python")
    assert "Exec=/venv/bin/python -m padbridge gui" in text and "Name=Konkatter" in text


def test_the_app_grid_gets_the_icon(tmp_path, monkeypatch):
    monkeypatch.setattr(linux_gui, "DESKTOP_FILE", tmp_path / "apps/padbridge.desktop")
    monkeypatch.setattr(linux_gui, "ICON_FILE", tmp_path / "icons/app.svg")
    linux_gui.install_desktop_entry()
    assert "<svg" in (tmp_path / "icons/app.svg").read_text()
    assert f"Icon={linux_gui.APP_ID}" in linux_gui.DESKTOP_FILE.read_text()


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


def test_the_hint_follows_the_search():
    hints = [search_hint("", True, state) for state in (IDLE, SEARCHING, FINISHED)]
    assert "click Search" in hints[0][1]
    assert hints[1][0] == "Searching…"
    assert hints[2] == search_hint("", True) and len(set(hints)) == 3
    assert "Turn on Wireless" in search_hint("", False, SEARCHING)[1]
    assert "does not work" in search_hint("no Avahi", True, FINISHED)[0]


def test_every_picture_choice_is_a_valid_setting():
    for size in SIZES:
        assert size.value[0] % 128 == 0  # the Intel encoder garbles other widths
        assert f"{size.value[0]} x {size.value[1]}" in size.detail
        with_overrides(Config(), video_width=size.value[0], video_height=size.value[1])
    for rate, quality in zip(RATES, QUALITIES, strict=False):
        with_overrides(Config(), video_fps=rate.value[0], video_bitrate_kbps=quality.value[0])


def test_the_defaults_are_the_recommended_choices():
    v = VideoConfig()
    for choices, value in (
        (SIZES, (v.width, v.height)), (RATES, (v.fps,)), (QUALITIES, (v.bitrate_kbps,)),
    ):  # fmt: skip
        assert "Recommended" in choices[position(choices, value)].detail
        assert with_current(choices, value) == choices


def test_a_value_set_by_hand_is_shown_and_not_replaced():
    choices = with_current(RATES, (48,))
    assert choices[position(choices, (48,))].label == "Custom" and len(choices) == len(RATES) + 1


def test_display_status_in_plain_words():
    ok = {"components": {"display": {"state": "ok", "detail": "virtual monitor Meta-0"}}}
    here = ok | {"session": {"client": {"name": "Tab"}}}
    assert display_status(None, False)[0] == "Konkatter is stopped"
    assert display_status(None, True)[0] == "Starting"
    assert display_status(ok, True)[0] == "No device connected"
    assert display_status(here, True)[0] == "Tab is a screen of this PC"
    shown = here | {"mirror": {"state": "showing"}}
    assert display_status(shown, True)[0] == "Tab is shown on this PC"
    broken = here | {"components": {"display": {"state": "failed", "detail": "no GNOME"}}}
    assert display_status(broken, True) == ("The screen does not work", "no GNOME")


def test_a_restart_is_due_only_while_the_host_runs_other_settings():
    saved = Config(name="desk")
    assert not restart_needed(None, saved)
    assert not restart_needed({"settings": saved.window_settings()}, saved)
    assert restart_needed({"settings": Config().window_settings()}, saved)
    assert restart_needed({"pid": 1}, Config())  # a host older than the window


def test_installing_the_app_also_compiles_it(monkeypatch):
    ran = []
    monkeypatch.setattr(state, "run", lambda *cmd: ran.append(cmd) or "")
    assert state.install_app() == ""
    assert ran[0][1:] == ("-d", "install", "-r", str(state.APK))
    assert "compile" in ran[1]
    assert ran[1][-1] == Config().android_package


def test_a_failed_install_is_reported_and_a_failed_compile_is_not(monkeypatch):
    monkeypatch.setattr(state, "run", lambda *cmd: "no device" if "install" in cmd else "")
    assert state.install_app() == "no device"
    monkeypatch.setattr(state, "run", lambda *cmd: "" if "install" in cmd else "no compiler")
    assert state.install_app() == ""
