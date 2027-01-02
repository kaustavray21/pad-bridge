import pytest
from padbridge import app, control
from padbridge.nearby import (
    AVAILABLE,
    CONNECTED,
    NEW,
    OFFLINE,
    Listed,
    Nearby,
    NearbyBrowser,
    device_list,
)

A, B, C = "a" * 16, "b" * 16, "c" * 16


def known(key_id, device_id=None, name=""):
    return {"key_id": key_id, "device_id": device_id, "name": name, "last_seen": None}


def test_each_device_is_listed_once_in_its_state():
    devices = device_list(
        [known("pad-1", A, "Off"), known("pad-2", B, "Near"), known("pad-3", C, "Here")],
        [Nearby(B, "Near"), Nearby(C, "Here"), Nearby("d" * 16, "zeta"), Nearby("e" * 16, "Alpha")],
        {"key_id": "pad-3", "route": "wireless", "rtt_ms": 9.0},
    )
    assert [(d.state, d.name) for d in devices] == [
        (CONNECTED, "Here"), (AVAILABLE, "Near"), (OFFLINE, "Off"), (NEW, "Alpha"), (NEW, "zeta"),
    ]  # fmt: skip
    assert (devices[0].route, devices[0].rtt_ms) == ("wireless", 9.0)


def test_a_device_paired_before_ids_existed_still_shows():
    assert [d.name for d in device_list([known("pad-1")], [], None)] == ["Paired device"]


def item(name, interface=2):
    return (interface, 0, name, "_padbridge-app._tcp", "local", 0)


def found(name, txt, interface=2):
    records = [list(t.encode()) for t in txt]
    return (interface, 0, name, "_padbridge-app._tcp", "local", "h", 0, "10.0.0.2", 9, records, 0)


def test_the_browser_follows_announcements(monkeypatch):
    changes = []
    browser = NearbyBrowser(lambda: changes.append(len(browser.found)))
    freed = []
    monkeypatch.setattr(browser, "_prepare", lambda kind, args: f"/{kind}")
    monkeypatch.setattr(browser, "_call", lambda *a: None)
    monkeypatch.setattr(browser, "_subscribe", lambda *a: None)
    monkeypatch.setattr(browser, "_free", lambda kind, path: freed.append(path))
    pytest.importorskip("gi")
    browser._on_browser("ItemNew", item("Tab"))
    browser._on_browser("ItemNew", item("Tab", interface=3))  # Wi-Fi and Ethernet both see it
    browser._on_resolver("Found", found("Tab", ["v=1.8", f"id={A}"]))
    browser._on_resolver("Found", found("Tab", ["v=1.8", f"id={A}"], interface=3))
    assert browser.found == [Nearby(A, "Tab")]
    browser._on_browser("ItemNew", item("Odd"))
    browser._on_resolver("Found", found("Odd", ["id=../../x"]))
    assert len(browser.found) == 1
    browser._on_browser("ItemRemove", item("Tab"))
    assert browser.found == [Nearby(A, "Tab")]
    browser._on_browser("ItemRemove", item("Tab", interface=3))
    assert browser.found == [] and len(freed) == 2
    browser._on_resolver("Found", found("Tab", [f"id={A}"]))  # a late answer
    assert browser.found == []


def test_the_browser_listens_for_answers_before_it_asks(monkeypatch):
    gi = pytest.importorskip("gi")
    assert gi
    from gi.repository import Gio

    class Bus:
        def call_sync(self, *a):
            return type("Reply", (), {"unpack": lambda self: (":1.7",)})()

        def signal_subscribe(self, sender, interface, member, path, *a):
            order.append((sender, interface.rsplit(".", 1)[1], path))
            return len(order)

    order: list = []
    monkeypatch.setattr(Gio, "bus_get_sync", lambda *a: Bus())
    browser = NearbyBrowser(lambda: None)
    monkeypatch.setattr(browser, "_prepare", lambda kind, args: f"/{kind}")
    monkeypatch.setattr(browser, "_call", lambda path, kind, method, *a: order.append(method))
    browser.start()
    # Avahi's own bus name, and every resolver: both answers from its cache were lost before.
    assert order == [
        (":1.7", "ServiceResolver", None),
        (":1.7", "ServiceBrowser", "/ServiceBrowser"),
        "Start",
    ]
    browser._on_browser("ItemNew", item("Tab"))
    assert order[3:] == ["Start"]


def test_a_paired_device_can_be_asked_without_a_search():
    assert Listed(OFFLINE, "Tab", "pad-1", A).can_ask
    assert Listed(AVAILABLE, "Tab", "pad-1", A).can_ask
    assert not Listed(OFFLINE, "Old", "pad-2").can_ask  # an old app never said which it is
    assert not Listed(CONNECTED, "Tab", "pad-1", A).can_ask
    assert not Listed(NEW, "Tab", None, A).can_ask


def test_the_window_waits_longer_than_the_host():
    assert app.CONNECT_SECONDS >= 30 and control.COMMAND_TIMEOUT > app.CONNECT_SECONDS + 10
