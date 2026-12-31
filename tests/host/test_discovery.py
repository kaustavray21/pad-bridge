from padbridge.transport.discovery import AvahiAnnouncer, AvahiAsk, host_name


def test_the_chosen_name_is_used_else_the_hostname():
    assert host_name(" Living room ") == "Living room"
    assert host_name() == host_name("  ") != ""


def test_a_name_already_taken_gets_a_number_and_stays_within_63_bytes(monkeypatch):
    announcer = AvahiAnnouncer("é" * 31)  # 62 bytes
    announcer._group = "/group"
    monkeypatch.setattr(announcer, "_call", lambda *_args: (3,))  # COLLISION
    assert not announcer.healthy()
    assert announcer._name.endswith(" (2)") and len(announcer._name.encode()) <= 63


def test_a_request_to_a_device_carries_the_chosen_name(monkeypatch):
    sent = []
    ask = AvahiAsk("Living room")
    monkeypatch.setattr(ask, "_publish", lambda *args: sent.append(args))
    ask.ask([], 27201, bytes(32), "abc", "pair")
    assert b"name=Living room" in sent[0][4]
