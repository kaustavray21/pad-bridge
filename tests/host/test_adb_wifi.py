import subprocess

import pytest
from padbridge.transport.adb import Adb, AdbError
from padbridge.transport.adb_wifi import ALLOW, TURN_ON, WifiAdb, _AdbBrowser

TABLET = "192.168.1.20"


class FakeAdb:
    """The adb command: remembers what ran and which devices are connected."""

    def __init__(self, answer="connected to {}"):
        self.answer, self.ran, self.connected = answer, [], []

    def __call__(self, cmd, **_):
        self.ran.append(cmd[1:])
        out = ""
        if cmd[1] == "connect":
            out = self.answer.format(cmd[2])
            if "connected to" in out:
                self.connected.append(cmd[2])
        elif cmd[1] == "disconnect":
            self.connected = [c for c in self.connected if c != cmd[2]]
        elif cmd[1] == "devices":
            out = "List\n" + "".join(f"{c}\tdevice\n" for c in self.connected)
        return subprocess.CompletedProcess(cmd, 0, out, "")

    def count(self, verb):
        return sum(c[0] == verb for c in self.ran)


def wifi(fake, ports):
    return WifiAdb(lambda: Adb(runner=fake), ports.get)


def test_it_opens_once_and_closes_what_it_opened():
    fake = FakeAdb()
    route = wifi(fake, {TABLET: 37955})
    assert route.open(TABLET).serial == f"{TABLET}:37955"
    route.open(TABLET)
    assert fake.count("connect") == 1
    route.close()
    assert fake.connected == []
    assert not route.is_open


def test_it_connects_again_after_the_connection_was_lost():
    fake, ports = FakeAdb(), {TABLET: 37955}
    route = wifi(fake, ports)
    route.open(TABLET)
    fake.connected.clear()
    ports[TABLET] = 40001  # Android picks a new port each time
    assert route.open(TABLET).serial == f"{TABLET}:40001"


def test_only_the_device_of_the_session_is_used():
    fake = FakeAdb()
    with pytest.raises(AdbError, match="Wireless debugging") as error:
        wifi(fake, {"192.168.1.99": 37955}).open(TABLET)
    assert str(error.value) == TURN_ON
    assert fake.count("connect") == 0


def test_a_device_that_does_not_trust_this_pc_says_how_to_allow_it():
    route = wifi(FakeAdb("failed to connect to {}"), {TABLET: 37955})
    with pytest.raises(AdbError) as error:
        route.open(TABLET)
    assert str(error.value) == ALLOW
    assert not route.is_open


def test_a_connection_someone_else_made_stays_open():
    fake = FakeAdb("already connected to {}")
    route = wifi(fake, {TABLET: 37955})
    route.open(TABLET)
    route.close()
    assert fake.connected == [f"{TABLET}:37955"]


def test_the_search_matches_the_address():
    browser = _AdbBrowser()
    browser._resolvers = {(2, "adb-A"): "/1", (2, "adb-B"): "/2"}
    for name, address, port in (("adb-A", "192.168.1.99", 1111), ("adb-B", TABLET, 2222)):
        kind = _AdbBrowser.KIND
        browser._on_resolver("Found", (2, 0, name, kind, "local", "h", 0, address, port, [], 0))
    assert browser.port(TABLET) == 2222
    assert browser.port("192.168.1.50") is None


@pytest.mark.parametrize("network", [f"{TABLET}:37955", "adb-SER1-x1Y2z3._adb-tls-connect._tcp"])
def test_the_cable_is_chosen_while_the_same_tablet_is_also_on_wifi(network):
    fake = FakeAdb()
    fake.connected = [network, "SER1"]
    assert Adb(runner=fake).select_device() == "SER1"
    fake.connected = [network]
    with pytest.raises(AdbError, match="no ADB device"):
        Adb(runner=fake).select_device()
