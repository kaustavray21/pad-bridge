"""The host loop: the virtual monitor follows a wireless session when adb sees nothing."""

import asyncio
import base64
import os
import signal
from typing import ClassVar

import pytest
from padbridge import app
from padbridge.config import Config
from padbridge.control import run_command
from padbridge.diagnostics.status import Component, StatusFile
from padbridge.pairing import KeyStore
from padbridge.platform import WINDOWS
from padbridge.protocol.errors import ProtocolError
from padbridge.transport.adb import AdbError
from padbridge.transport.lan import Address, WirelessSwitch
from test_lan import WirelessTablet
from test_transport import KEY, until

pytest.importorskip("cryptography")

from padbridge.transport.identity import load_or_create


class NoAdb:
    def __init__(self, serial=None):
        self.serial = serial

    def select_device(self):
        raise AdbError("no ADB device connected")


class FakeVideo:
    width, height, fps, encoder = 1792, 1280, 30, "fake"
    input_backend = None
    failed = encoder_restart_due = False
    current = None

    def __init__(self, *args, **kwargs):
        self.pipeline = None
        FakeVideo.current = self

    def restart(self):
        self.pipeline = object()
        return {"display": Component("ok", "fake")}

    def check(self):
        return {}

    def close(self):
        self.pipeline = None


class FakeAsk:
    asked: ClassVar[list] = []

    def __init__(self, _name):
        pass

    def ask(self, addresses, port, fingerprint, device_id, action):
        self.asked.append((port, device_id, action))

    def withdraw(self):
        self.asked.clear()


@pytest.fixture
async def host(tmp_path, monkeypatch):
    if WINDOWS:
        pytest.skip("the host does not run on Windows yet")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr(app, "Adb", NoAdb)
    monkeypatch.setattr(app, "VideoService", FakeVideo)
    monkeypatch.setattr(app, "AvahiAnnouncer", lambda _name: None)
    monkeypatch.setattr(app, "AvahiAsk", FakeAsk)
    monkeypatch.setattr(app, "CONNECT_SECONDS", 0.5)
    monkeypatch.setattr(app, "SystemVolume", lambda: None)
    monkeypatch.setattr(app, "SoundOutputs", lambda: None)
    monkeypatch.setattr(app, "physical_outputs", list)
    monkeypatch.setattr(app, "probe_encoders", lambda: {"fake": True})
    monkeypatch.setattr(app, "choose_encoder", lambda *_: "fake")
    monkeypatch.setattr(app, "ADB_POLL_SECONDS", 0.05)
    monkeypatch.setattr(app, "UNPLUG_GRACE", 0.3)
    monkeypatch.setattr(
        "padbridge.transport.lan.LanListener.__init__.__kwdefaults__",
        {**app.LanListener.__init__.__kwdefaults__,
         "addresses": lambda _only: [Address("lo", 1, "127.0.0.1")]},
    )  # fmt: skip
    keys = KeyStore()
    keys.save("pad-01", KEY)
    WirelessSwitch().set(True)
    status = StatusFile(app.default_status_path())
    config = Config(port=27950, wireless_port=27951)
    task = asyncio.create_task(app.run_host(config, keystore=keys, status_file=status))

    def wireless():
        return ((status.read() or {}).get("wireless") or {}).get("state")

    await until(lambda: wireless() == "ready", timeout=5)
    yield status
    os.kill(os.getpid(), signal.SIGTERM)
    assert await asyncio.wait_for(task, 5) == 0


async def test_monitor_follows_the_wireless_session(host):
    video = FakeVideo.current
    await asyncio.sleep(0.15)
    assert video.pipeline is None  # wireless on is not enough: nobody is watching
    tablet = WirelessTablet(27951)
    await tablet.connect()
    await until(lambda: video.pipeline is not None)
    assert host.read()["session"]["route"] == "wireless"
    tablet.close()
    await asyncio.sleep(0.1)
    assert video.pipeline is not None  # a short dropout keeps every window in place
    await until(lambda: video.pipeline is None)


async def test_turning_wireless_off_reaches_a_running_host(host):
    WirelessSwitch().set(False)
    await until(lambda: host.read()["wireless"]["state"] == "off")


async def test_the_host_remembers_who_was_here(host):
    assert host.read()["devices"] == [
        {"key_id": "pad-01", "name": "", "device_id": None, "last_seen": None}
    ]
    tablet = WirelessTablet(27951)
    tablet.device_id = "0b7d52e19c3fa684"
    await tablet.connect()
    identity = load_or_create()
    assert tablet.challenge["host_id"] == identity.fingerprint.hex()[:16]
    await until(lambda: host.read()["devices"][0]["last_seen"] is not None)
    assert host.read()["devices"][0]["name"] == "test"
    assert host.read()["devices"][0]["device_id"] == "0b7d52e19c3fa684"
    tablet.close()
    text = host.path.read_text() + (host.path.parent / "devices.json").read_text()
    assert base64.b64encode(KEY).decode() not in text


async def test_connect_disconnect_and_forget_from_the_pc(host):
    ident = "0b7d52e19c3fa684"
    connecting = asyncio.create_task(asyncio.to_thread(run_command, "connect", ident))
    await until(lambda: FakeAsk.asked == [(27951, ident, "connect")])
    tablet = WirelessTablet(27951)
    tablet.device_id = ident
    await tablet.connect()
    assert await connecting == ""
    assert FakeAsk.asked == []
    assert await asyncio.to_thread(run_command, "disconnect", "pad-01") == ""
    assert (await tablet.recv_until("bye"))["reason"] == "user"
    assert "not connected" in await asyncio.to_thread(run_command, "disconnect", "pad-01")
    assert "did not answer" in await asyncio.to_thread(run_command, "connect", ident)
    again = WirelessTablet(27951)
    await again.connect()
    assert await asyncio.to_thread(run_command, "forget", "pad-01") == ""
    assert (await again.recv_until("bye"))["reason"] == "user"
    await until(lambda: host.read()["devices"] == [])
    with pytest.raises(ProtocolError, match="auth_failed"):
        await WirelessTablet(27951).connect()
