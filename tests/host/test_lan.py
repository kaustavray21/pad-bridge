"""The local-network listener: TLS only, per-address limits, address selection (§1.1)."""

import asyncio
import json
import socket
import ssl

import pytest
from padbridge.protocol.errors import ProtocolError
from padbridge.transport import server as server_module
from padbridge.transport.lan import Address, LanListener, WirelessSwitch, parse_addresses
from padbridge.transport.server import AddressThrottle, AuthThrottle, HostServer
from test_transport import KEYS, FakeTablet, until

pytest.importorskip("cryptography")

from padbridge.transport.identity import load_or_create

LOCAL = [Address("lo", 1, "127.0.0.1")]


def client_context():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    return context


class WirelessTablet(FakeTablet):
    source = "127.0.0.1"

    async def open(self):
        self.reader, self.writer = await asyncio.open_connection(
            "127.0.0.1", self.port, ssl=client_context(), local_addr=(self.source, 0)
        )


@pytest.fixture
async def server():
    srv = HostServer(KEYS.get, port=0, heartbeat_ms=100, handshake_timeout=0.5)
    await srv.start()
    yield srv
    await srv.close()


@pytest.fixture
async def lan(server, tmp_path):
    listener = LanListener(
        server, 0,
        identity=lambda: load_or_create(tmp_path / "id.pem"),
        addresses=lambda _only: LOCAL,
    )  # fmt: skip
    await listener.update(True)
    assert listener.state == "ready", listener.detail
    return listener


async def test_a_session_runs_over_tls(server, lan):
    tablet = WirelessTablet(server.lan_port)
    await tablet.connect()
    await until(lambda: server.active is not None)
    assert server.active.describe()["route"] == "wireless"
    await tablet.send({"type": "ping", "t_us": 42})
    assert (await tablet.recv_until("pong"))["echo_t_us"] == 42
    tablet.close()


async def test_plain_tcp_is_refused(server, lan):
    tablet = FakeTablet(server.lan_port)
    await tablet.open()
    await tablet.send_raw(b"PB\x01" + bytes(61))
    data = b""
    try:
        while chunk := await asyncio.wait_for(tablet.reader.read(1024), 3):
            data += chunk
    except ConnectionResetError:
        pass
    assert b"challenge" not in data
    assert server.active is None


async def test_usb_replaces_a_wireless_session_of_the_same_tablet(server, lan):
    wireless, usb = WirelessTablet(server.lan_port), FakeTablet(server.port)
    await wireless.connect()
    await usb.connect()
    assert (await wireless.recv_until("bye"))["reason"] == "restart"
    assert server.active.describe()["route"] == "usb"
    usb.close()


async def test_failed_logins_lock_out_only_their_own_address(server, lan):
    server.lan_throttles = AddressThrottle(lambda: AuthThrottle(max_failures=2))
    for _ in range(2):
        with pytest.raises(ProtocolError):
            await WirelessTablet(server.lan_port, key=b"\x09" * 32).connect()
    with pytest.raises(ProtocolError):  # right key, but this address is locked out
        await WirelessTablet(server.lan_port).connect()
    other = WirelessTablet(server.lan_port)
    other.source = "127.0.0.2"
    await other.connect()
    other.close()
    usb = FakeTablet(server.port)
    await usb.connect()
    usb.close()


def test_the_number_of_remembered_addresses_is_bounded(monkeypatch):
    monkeypatch.setattr(server_module, "MAX_THROTTLES", 3)
    throttles = AddressThrottle()
    first = throttles.of("10.0.0.1")
    for n in range(2, 5):
        throttles.of(f"10.0.0.{n}")
    assert throttles.of("10.0.0.4") is throttles.of("10.0.0.4")
    assert throttles.of("10.0.0.1") is not first


async def test_strangers_cannot_use_up_the_listener(server, lan, monkeypatch):
    monkeypatch.setattr(server_module, "MAX_LAN_STRANGERS", 1)
    first, second = WirelessTablet(server.lan_port), WirelessTablet(server.lan_port)
    await first.open()
    await first.recv()  # its challenge
    with pytest.raises((ConnectionError, asyncio.IncompleteReadError)):
        await second.open()
        await second.recv()
    first.close()


async def test_turning_wireless_off_ends_the_session_and_closes_the_port(server, lan):
    tablet = WirelessTablet(server.lan_port)
    port = server.lan_port
    await tablet.connect()
    await lan.update(False)
    assert lan.state == "off"
    assert await tablet.closed()
    with pytest.raises(OSError):
        await asyncio.open_connection("127.0.0.1", port)
    usb = FakeTablet(server.port)
    await usb.connect()
    usb.close()


async def test_the_listener_follows_the_network(server, tmp_path):
    current = []
    listener = LanListener(
        server, 0,
        identity=lambda: load_or_create(tmp_path / "id.pem"),
        addresses=lambda _only: list(current),
    )  # fmt: skip
    await listener.update(True)
    assert (listener.state, server.lan_port) == ("waiting", None)
    current[:] = LOCAL
    await listener.update(True)
    assert listener.state == "ready"
    current[:] = [Address("lo", 1, "127.0.0.2")]
    await listener.update(True)
    assert listener.detail.startswith("127.0.0.2:")
    current.clear()
    await listener.update(True)
    assert (listener.state, server.lan_port) == ("waiting", None)


async def test_a_taken_port_is_reported_and_retried(server, tmp_path):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        listener = LanListener(
            server, taken.getsockname()[1],
            identity=lambda: load_or_create(tmp_path / "id.pem"),
            addresses=lambda _only: LOCAL,
        )  # fmt: skip
        await listener.update(True)
        assert listener.state == "failed"
    await listener.update(True)
    assert listener.state == "ready"


def test_only_physical_interfaces_unless_one_is_named():
    def link(index, name, ip, scope="global"):
        info = {"family": "inet", "local": ip, "scope": scope}
        return {"ifindex": index, "ifname": name, "addr_info": [info]}

    output = json.dumps(
        [
            link(1, "lo", "127.0.0.1", "host"),
            link(2, "wlan0", "192.168.1.4"),
            link(3, "tailscale0", "100.64.0.1"),
            link(4, "docker0", "172.17.0.1"),
        ]
    )
    physical = {"wlan0"}.__contains__
    assert parse_addresses(output, None, physical) == [Address("wlan0", 2, "192.168.1.4")]
    assert [a.ip for a in parse_addresses(output, "tailscale0", physical)] == ["100.64.0.1"]
    assert parse_addresses("", None, physical) == []


def test_the_switch_is_off_until_turned_on(tmp_path):
    switch = WirelessSwitch(tmp_path / "state" / "wireless.json")
    assert not switch.on
    switch.set(True)
    assert WirelessSwitch(switch.path).on
    switch.set(False)
    assert not switch.on
    switch.path.write_text("[1]")
    assert not switch.on


class FakeAnnouncer:
    def __init__(self):
        self.calls, self.up, self.error = [], False, None

    def announce(self, addresses, port, fingerprint):
        if self.error:
            raise self.error
        self.up = True
        self.calls.append(([a.ip for a in addresses], port, len(fingerprint)))

    def healthy(self):
        return self.up

    def withdraw(self):
        self.up = False
        self.calls.append("withdraw")


async def test_the_host_is_announced_only_while_listening(server, tmp_path):
    announcer = FakeAnnouncer()
    listener = LanListener(
        server, 0,
        identity=lambda: load_or_create(tmp_path / "id.pem"),
        addresses=lambda _only: LOCAL,
        announcer=announcer,
    )  # fmt: skip
    await listener.update(False)
    assert announcer.calls == []
    await listener.update(True)
    await listener.update(True)
    announced = (["127.0.0.1"], server.lan_port, 32)
    assert announcer.calls == [announced]
    announcer.up = False  # Avahi restarted
    await listener.update(True)
    assert announcer.calls == [announced, announced]
    await listener.update(False)
    assert announcer.calls[-1] == "withdraw"
    announcer.error = OSError("no Avahi")
    await listener.update(True)
    assert listener.state == "ready" and "not announced: no Avahi" in listener.detail


async def test_a_vanished_tablet_is_dropped_even_while_a_send_to_it_is_stuck(server, lan):
    """Regression: after a network change the heartbeat waited for the same stuck send."""
    tablet = WirelessTablet(server.lan_port)
    await tablet.connect()
    await until(lambda: server.active is not None)
    async with server.active._write_lock:  # as while video waits for a peer that is gone
        await until(lambda: server.active is None, timeout=4)
    tablet.close()
