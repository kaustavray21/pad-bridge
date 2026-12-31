import pytest
from padbridge.nearby import AVAILABLE, CONNECTED, NEW, OFFLINE, Nearby, NearbyBrowser, device_list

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
