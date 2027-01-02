import json
from pathlib import Path

import pytest
from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.handshake import (
    LABEL_HELLO,
    LABEL_WELCOME,
    ClientHandshake,
    HostHandshake,
    b64,
    compute_proof,
    device_id,
    device_name,
)
from padbridge.protocol.messages import decode_message, encode_message

ROOT = Path(__file__).resolve().parents[2]
VEC = json.loads((ROOT / "protocol/test-vectors/v1/framing-handshake.json").read_text())[
    "handshake"
]
KEY = bytes.fromhex(VEC["key_hex"])
HOST_NONCE = bytes([0xA5]) * 32
CLIENT_NONCE = bytes(range(32, 64))
CAPS = ["video.h264", "input.touch", "input.stylus"]


def make_pair(client_key=KEY, key_id="pad-01"):
    host = HostHandshake(
        {"pad-01": KEY}.get, host_version="0.1.0", nonce=HOST_NONCE, session_id="sess-0001"
    )
    client = ClientHandshake(
        key_id,
        client_key,
        capabilities=CAPS,
        app_version="0.1.0-dev",
        model="OPD2305",
        android_sdk=34,
        nonce=CLIENT_NONCE,
    )
    return host, client


def wire(msg):
    """Send a message through real framing, as the transport will."""
    return decode_message(encode_message(msg))


def test_proofs_match_shared_vector():
    assert VEC["host_nonce_b64"] == b64(HOST_NONCE)
    assert VEC["client_nonce_b64"] == b64(CLIENT_NONCE)
    assert compute_proof(KEY, LABEL_HELLO, HOST_NONCE, CLIENT_NONCE) == VEC["hello_proof"]
    assert compute_proof(KEY, LABEL_WELCOME, HOST_NONCE, CLIENT_NONCE) == VEC["welcome_proof"]


def test_successful_handshake_negotiates_session():
    host, client = make_pair()
    hello = client.receive_challenge(wire(host.challenge()))
    assert hello["auth"]["proof"] == VEC["hello_proof"]
    welcome = host.receive_hello(wire(hello))
    assert welcome["auth"]["proof"] == VEC["welcome_proof"]
    session = client.receive_welcome(wire(welcome))
    assert session == host.session
    assert session.capabilities == {"video.h264", "input.touch"}  # stylus not offered by host
    assert (session.minor, session.key_id, session.session_id) == (10, "pad-01", "sess-0001")


def test_handshake_messages_satisfy_schema():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((ROOT / "protocol/schemas/v1/messages.schema.json").read_text())
    validator = jsonschema.Draft202012Validator(schema)
    host, client = make_pair()
    challenge = host.challenge()
    hello = client.receive_challenge(challenge)
    welcome = host.receive_hello(hello)
    for msg in (challenge, hello, welcome, ProtocolError("auth_failed", "x").to_message()):
        assert validator.is_valid(msg), list(validator.iter_errors(msg))


@pytest.mark.parametrize(("client_key", "key_id"), [(b"\x01" * 32, "pad-01"), (KEY, "unknown-pad")])
def test_wrong_key_or_unknown_id_fails_auth(client_key, key_id):
    host, client = make_pair(client_key, key_id)
    hello = client.receive_challenge(host.challenge())
    with pytest.raises(ProtocolError) as info:
        host.receive_hello(hello)
    assert info.value.code == "auth_failed" and info.value.fatal
    assert host.session is None


def test_replayed_hello_fails_against_new_challenge():
    host, client = make_pair()
    hello = client.receive_challenge(host.challenge())
    fresh_host = HostHandshake({"pad-01": KEY}.get)  # new random nonce
    fresh_host.challenge()
    with pytest.raises(ProtocolError, match="auth_failed"):
        fresh_host.receive_hello(hello)


def test_major_version_mismatch():
    host, client = make_pair()
    hello = client.receive_challenge(host.challenge())
    hello["protocol"] = {"major": 2, "minor": 0}
    with pytest.raises(ProtocolError) as info:
        host.receive_hello(hello)
    assert info.value.code == "version_unsupported"


def test_higher_client_minor_negotiates_down():
    host, client = make_pair()
    hello = client.receive_challenge(host.challenge())
    hello["protocol"]["minor"] = 8
    assert host.receive_hello(hello)["protocol"] == {"major": 1, "minor": 8}


def test_older_client_minor_is_kept():
    """A 1.0 tablet app keeps working with a 1.1 host; it is never sent audio."""
    host, client = make_pair()
    hello = client.receive_challenge(host.challenge())
    hello["protocol"]["minor"] = 0
    assert host.receive_hello(hello)["protocol"] == {"major": 1, "minor": 0}


@pytest.mark.parametrize(
    "mutate",
    [
        lambda h: h.pop("auth"),
        lambda h: h["auth"].update(client_nonce="short"),
        lambda h: h.update(capabilities="video.h264"),
        lambda h: h.update(protocol={"minor": 0}),
    ],
    ids=["no-auth", "bad-nonce", "caps-not-list", "no-major"],
)
def test_malformed_hello_rejected(mutate):
    host, client = make_pair()
    hello = client.receive_challenge(host.challenge())
    mutate(hello)
    with pytest.raises(ProtocolError) as info:
        host.receive_hello(hello)
    assert info.value.code in {"auth_failed", "invalid_message"}


def test_hello_before_challenge_and_second_hello_are_not_ready():
    host, client = make_pair()
    with pytest.raises(ProtocolError, match="not_ready"):
        host.receive_hello({"type": "hello"})
    hello = client.receive_challenge(host.challenge())
    host.receive_hello(hello)
    with pytest.raises(ProtocolError, match="not_ready"):
        host.receive_hello(hello)


def test_client_rejects_forged_welcome():
    host, client = make_pair()
    welcome = host.receive_hello(client.receive_challenge(host.challenge()))
    welcome["auth"]["proof"] = VEC["hello_proof"]  # reflected hello proof must not pass
    with pytest.raises(ProtocolError, match="auth_failed"):
        client.receive_welcome(welcome)


def test_client_surfaces_host_error():
    host, client = make_pair()
    client.receive_challenge(host.challenge())
    with pytest.raises(ProtocolError) as info:
        client.receive_welcome({"type": "error", "code": "busy", "fatal": True})
    assert info.value.code == "busy"


def test_the_challenge_names_the_host_only_when_known():
    assert set(HostHandshake({}.get).challenge()) == {"type", "host_nonce"}
    named = HostHandshake({}.get, host_id="3f9a0c417be2d85e", host_name="desk").challenge()
    assert (named["host_id"], named["host_name"]) == ("3f9a0c417be2d85e", "desk")


@pytest.mark.parametrize(
    ("device", "name", "ident"),
    [
        ({"model": "OPD2305"}, "OPD2305", None),  # protocol 1.7
        ({"model": "OPD2305", "name": "My\n tablet", "id": "0" * 16}, "My tablet", "0" * 16),
        ({"model": "OPD2305", "name": " ", "id": "../../etc"}, "OPD2305", None),
        ({"model": "OPD2305", "name": "n" * 100, "id": 5}, "n" * 64, None),
        (None, "", None),
    ],
)
def test_device_name_and_id_are_cleaned(device, name, ident):
    assert (device_name(device), device_id(device)) == (name, ident)
