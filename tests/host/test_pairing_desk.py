"""Pairing over real TLS sockets and the control socket (PROTOCOL.md §5.5)."""

import asyncio
import hashlib

import pytest
from padbridge import control
from padbridge.pairing import KeyStore
from padbridge.platform import WINDOWS
from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.pairing import ClientPairing
from padbridge.transport import pairing_desk
from padbridge.transport.lan import LanListener
from padbridge.transport.pairing_desk import PairingDesk
from padbridge.transport.server import HostServer
from test_lan import LOCAL, WirelessTablet
from test_transport import FakeTablet, until

pytest.importorskip("cryptography")

from padbridge.transport.identity import load_or_create


class Setup:
    def __init__(self, tmp_path):
        self.keys = KeyStore(tmp_path / "keys.json")
        self.desk = PairingDesk(self.keys, lambda: self.lan.identity.fingerprint, "my-pc")
        self.server = HostServer(self.keys.get, port=0, handshake_timeout=0.5, pairing=self.desk)
        self.lan = LanListener(
            self.server, 0,
            identity=lambda: load_or_create(tmp_path / "id.pem"),
            addresses=lambda _only: LOCAL,
        )  # fmt: skip

    async def event(self, window, kind):
        event = await asyncio.wait_for(window.events.get(), 3)
        assert event["event"] == kind, event
        return event


class PairingTablet(WirelessTablet):
    replaces = None
    device_id = None

    async def exchange(self):
        """Up to the code; returns the ClientPairing."""
        await self.open()
        assert (await self.recv())["type"] == "challenge"
        der = self.writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
        self.fingerprint = hashlib.sha256(der).digest()
        pairing = ClientPairing(
            self.fingerprint,
            model="Phone\n1",
            android_sdk=30,
            replaces=self.replaces,
            device_id=self.device_id,
        )
        await self.send(pairing.request())
        await self.send(pairing.receive_nonce(await self.recv()))
        return pairing


@pytest.fixture
async def setup(tmp_path):
    s = Setup(tmp_path)
    await s.server.start()
    await s.lan.update(True)
    yield s
    await s.server.close()


async def test_pair_then_connect(setup):
    setup.keys.save("pad-old", bytes(32))
    window = setup.desk.open()
    tablet = PairingTablet(setup.server.lan_port)
    tablet.replaces = "pad-old"
    pairing = await tablet.exchange()
    event = await setup.event(window, "code")
    assert (event["code"], event["device"]) == (pairing.code, "Phone1")
    window.decide(True)
    await asyncio.sleep(0.05)
    assert setup.keys.key_ids() == ["pad-old"]  # the PC's yes alone issues nothing
    await tablet.send(pairing.confirm(True))
    paired = pairing.receive_result(await tablet.recv())
    assert (await setup.event(window, "paired"))["key_id"] == paired.key_id
    assert setup.keys.key_ids() == [paired.key_id]  # the replaced key is revoked
    again = WirelessTablet(setup.server.lan_port, key_id=paired.key_id, key=paired.key)
    await again.connect()
    again.close()
    assert await refused(setup) == "pairing_closed"  # one device per opening


async def refused(setup, tablet_class=PairingTablet, port=None):
    with pytest.raises(ProtocolError) as info:
        await tablet_class(port or setup.server.lan_port).exchange()
    return info.value.code


async def test_closed_unless_opened(setup):
    assert await refused(setup) == "pairing_closed"
    setup.desk.open(seconds=0)
    assert await refused(setup) == "pairing_closed"
    setup.desk.open().close()
    assert await refused(setup) == "pairing_closed"


async def test_never_over_plain_tcp(setup):
    setup.desk.open()
    tablet = FakeTablet(setup.server.port)
    await tablet.open()
    await tablet.recv()
    await tablet.send(ClientPairing(bytes(32), model="x", android_sdk=30).request())
    assert (await tablet.recv())["code"] == "pairing_closed"


async def test_no_key_unless_the_device_accepts(setup):
    window = setup.desk.open()
    tablet = PairingTablet(setup.server.lan_port)
    pairing = await tablet.exchange()
    await setup.event(window, "code")
    window.decide(True)
    await tablet.send(pairing.confirm(False))
    assert (await tablet.recv())["code"] == "pairing_failed"
    await setup.event(window, "failed")
    assert setup.keys.key_ids() == []


async def test_no_key_unless_the_pc_accepts(setup):
    window = setup.desk.open()
    tablet = PairingTablet(setup.server.lan_port)
    pairing = await tablet.exchange()
    await setup.event(window, "code")
    await tablet.send(pairing.confirm(True))
    window.decide(False)
    assert (await tablet.recv())["code"] == "pairing_failed"
    assert setup.keys.key_ids() == []


async def test_a_second_device_waits_while_one_is_pairing(setup):
    window = setup.desk.open()
    first = PairingTablet(setup.server.lan_port)
    await first.exchange()
    await setup.event(window, "code")
    assert await refused(setup) == "pairing_closed"
    first.close()
    await setup.event(window, "failed")  # a device that leaves ends its attempt
    await PairingTablet(setup.server.lan_port).exchange()
    await setup.event(window, "code")
    window.close()


async def test_an_altered_nonce_fails_and_attempts_are_limited(setup):
    window = setup.desk.open()
    for _ in range(pairing_desk.MAX_FAILURES):
        tablet = PairingTablet(setup.server.lan_port)
        await tablet.open()
        await tablet.recv()
        honest = ClientPairing(bytes(32), model="x", android_sdk=30)
        await tablet.send(honest.request())
        await tablet.send(honest.receive_nonce(await tablet.recv()))
        assert (await tablet.recv())["code"] == "pairing_failed"
        await setup.event(window, "failed")
    assert (await setup.event(window, "closed"))["detail"] == "too many failed attempts"
    assert await refused(setup) == "pairing_closed"


async def test_no_answer_times_out(setup, monkeypatch):
    monkeypatch.setattr(pairing_desk, "CONFIRM_SECONDS", 0.1)
    window = setup.desk.open()
    tablet = PairingTablet(setup.server.lan_port)
    await tablet.exchange()
    await setup.event(window, "code")
    assert (await tablet.recv())["code"] == "pairing_failed"
    assert (await setup.event(window, "failed"))["detail"] == "no answer"


async def test_control_socket_drives_pairing(setup, tmp_path):
    problem = "wireless is off"

    async def ready():
        return problem

    server = control.ControlServer(setup.desk, ready, tmp_path / "c.sock")
    await server.start()
    assert WINDOWS or (tmp_path / "c.sock").stat().st_mode & 0o077 == 0

    def run(answer):
        client = control.PairingClient(tmp_path / "c.sock")
        seen = []
        for event in client.events():
            seen.append(event)
            if event["event"] == "code":
                client.answer(answer)
        client.close()
        return seen

    assert await asyncio.to_thread(run, True) == [{"event": "closed", "detail": problem}]
    problem = ""
    running = asyncio.create_task(asyncio.to_thread(run, True))
    await until(lambda: setup.desk._window is not None)
    tablet = PairingTablet(setup.server.lan_port)
    pairing = await tablet.exchange()
    await tablet.send(pairing.confirm(True))
    pairing.receive_result(await tablet.recv())
    kinds = [e["event"] for e in await asyncio.wait_for(running, 3)]
    assert kinds == ["open", "code", "paired", "closed"]

    setup.desk._window = None
    client = await asyncio.to_thread(control.PairingClient, tmp_path / "c.sock")
    events = client.events()
    await asyncio.to_thread(next, events)
    window = setup.desk._window
    client.close()  # Ctrl+C or a closed window ends pairing
    await until(lambda: window.closed)
    await server.close()
    with pytest.raises(OSError, match="not running"):
        control.PairingClient(tmp_path / "c.sock")


async def test_pairing_opened_for_one_device_ignores_others(setup, tmp_path):
    chosen = "c" * 16
    asked = []

    async def ready():
        return ""

    async def ask(device_id):
        asked.append(device_id)
        return ""

    async def done():
        asked.append("done")

    server = control.ControlServer(setup.desk, ready, tmp_path / "c.sock", ask=ask, asked=done)
    await server.start()
    client = await asyncio.to_thread(control.PairingClient, tmp_path / "c.sock")
    events = client.events(chosen)
    assert (await asyncio.to_thread(next, events))["event"] == "open"
    assert asked == [chosen]
    assert await refused(setup) == "pairing_closed"  # a device without an ID
    tablet = PairingTablet(setup.server.lan_port)
    tablet.device_id = chosen
    await tablet.exchange()
    assert (await asyncio.to_thread(next, events))["event"] == "code"
    client.close()
    await until(lambda: asked == [chosen, "done"])
    await server.close()


async def test_commands_answer_once(setup, tmp_path):
    async def forget(device):
        return "" if device == "pad-1" else "it is not paired"

    async def ready():
        return ""

    path = tmp_path / "c.sock"
    server = control.ControlServer(setup.desk, ready, path, commands={"forget": forget})
    await server.start()
    assert await asyncio.to_thread(control.run_command, "forget", "pad-1", path) == ""
    assert await asyncio.to_thread(control.run_command, "forget", "x", path) == "it is not paired"
    assert await asyncio.to_thread(control.run_command, "dance", "x", path) == "unknown command"
    await server.close()
    assert "not running" in await asyncio.to_thread(control.run_command, "forget", "x", path)
