import json
from pathlib import Path

import pytest
from padbridge.diagnostics.report import format_report, host_running
from padbridge.diagnostics.status import (
    Component,
    StatusFile,
    initial_components,
    status_message,
)
from padbridge.encode.probe import choose_encoder, probe_encoders
from padbridge.platform import WINDOWS

ROOT = Path(__file__).resolve().parents[2]
ALL = {"vah264enc": True, "x264enc": True, "openh264enc": True}


@pytest.mark.parametrize(
    ("pref", "probed", "expected"),
    [
        ("auto", ALL, "vah264enc"),
        ("auto", {"vah264enc": False, "x264enc": True}, "x264enc"),
        ("auto", {}, None),
        ("x264enc", ALL, "x264enc"),
        ("vah264enc", {"vah264enc": False}, None),
    ],
)
def test_choose_encoder(linux_encoders, pref, probed, expected):
    assert choose_encoder(pref, probed) == expected


def test_probe_uses_injected_checker(linux_encoders):
    assert probe_encoders(lambda name: name == "x264enc") == {
        "vah264enc": False,
        "x264enc": True,
        "openh264enc": False,
    }


def test_initial_components_are_honest_about_missing_pieces(linux_encoders):
    comps = initial_components("auto", ALL)
    assert {k: c.state for k, c in comps.items()} == {
        "display": "unavailable",
        "capture": "unavailable",
        "encoder": "unavailable",
        "input": "unavailable",
    }
    assert comps["encoder"].name == "vah264enc"
    assert "P1.6" in comps["display"].detail


def test_missing_encoder_is_failed():
    comp = initial_components("vah264enc", {"vah264enc": False, "x264enc": True})["encoder"]
    assert comp.state == "failed" and "x264enc" in comp.detail


def test_status_message_matches_schema():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((ROOT / "protocol/schemas/v1/messages.schema.json").read_text())
    msg = status_message(initial_components("auto", ALL))
    assert jsonschema.Draft202012Validator(schema).is_valid(msg)


def test_component_rejects_unknown_state():
    with pytest.raises(ValueError):
        Component("fine")


def test_status_file_is_private_and_atomic(tmp_path):
    sf = StatusFile(tmp_path / "s" / "status.json")
    assert sf.read() is None
    sf.write({"a": 1})
    assert sf.read() == {"a": 1}
    assert WINDOWS or sf.path.stat().st_mode & 0o077 == 0
    sf.remove()
    sf.remove()
    assert sf.read() is None


def test_host_running_detects_lock(tmp_path):
    from padbridge.app import single_instance

    lock = tmp_path / "host.lock"
    assert not host_running(lock)
    with single_instance(lock):
        assert host_running(lock)
    assert not host_running(lock)


SNAPSHOT = {
    "pid": 42,
    "updated_at": "2026-11-21T16:00:00+00:00",
    "paired_tablets": 1,
    "transport": {"state": "ready", "detail": "", "device_port": 27200, "host_port": 27200},
    "session": {
        "key_id": "pad-1",
        "session_id": "abcdef0123",
        "connected_for_s": 75.2,
        "capabilities": ["video.h264"],
        "client": {"app_version": "0.1.0", "model": "OPD2305", "android_sdk": 34},
        "rtt_ms": 2.04,
    },
    "components": {k: c.to_wire() for k, c in initial_components("auto", ALL).items()},
}


def test_report_running_with_session():
    text = format_report(SNAPSHOT, running=True, offline={})
    assert "running, pid 42" in text
    assert "tablet tcp:27200 -> host tcp:27200" in text
    assert "pad-1 · abcdef01 · usb · 1m 15s · rtt 2.0 ms" in text
    assert "OPD2305 (Android API 34)" in text
    for key in ("display", "capture", "encoder", "input"):
        assert f"\n{key}" in text


def test_report_waiting_and_not_running():
    waiting = format_report(
        SNAPSHOT | {"session": None, "transport": {"state": "waiting", "detail": "no ADB device"}},
        running=True,
        offline={},
    )
    assert "waiting      no ADB device" in waiting and "waiting for the tablet app" in waiting
    stopped = format_report(None, running=False, offline={"paired_tablets": 0, "adb": "x"})
    assert "not running" in stopped and "padbridge run" in stopped


def test_report_lists_paired_devices():
    key_id = SNAPSHOT["session"]["key_id"]
    devices = [
        {"key_id": key_id, "name": "Tablet", "last_seen": "2026-12-31T10:00:00+00:00"},
        {"key_id": "pad-2", "name": "", "last_seen": None},
    ]
    text = format_report(SNAPSHOT | {"devices": devices}, running=True, offline={})
    assert "Tablet · last seen now" in text
    assert "? · last seen never" in text


def test_a_host_without_a_first_report_is_starting():
    from padbridge.diagnostics.report import format_report

    assert "starting" in format_report(None, running=True, offline={})
