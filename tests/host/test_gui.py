from padbridge.gui import desktop_entry, summary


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
