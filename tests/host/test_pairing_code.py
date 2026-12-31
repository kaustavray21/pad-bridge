"""The matching-code exchange (PROTOCOL.md §5.5), without sockets."""

import base64
import json
from pathlib import Path

import pytest
from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.pairing import (
    ClientPairing,
    HostPairing,
    PairedKey,
    commitment,
    pairing_code,
)

ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads((ROOT / "protocol/test-vectors/v1/pairing.json").read_text())["cases"]
FP = bytes([0xC3]) * 32


def client(fingerprint=FP, **kwargs):
    return ClientPairing(fingerprint, model="OPD2305", android_sdk=34, **kwargs)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["code"])
def test_shared_vectors(case):
    fingerprint = bytes.fromhex(case["fingerprint_hex"])
    host_nonce = base64.b64decode(case["host_nonce_b64"])
    client_nonce = base64.b64decode(case["client_nonce_b64"])
    assert (
        base64.b64encode(commitment(fingerprint, client_nonce)).decode() == (case["commitment_b64"])
    )
    assert pairing_code(fingerprint, host_nonce, client_nonce) == case["code"]


def test_both_sides_show_the_same_code_and_share_the_key():
    host, tablet = HostPairing(FP, "my-pc"), client(replaces="pad-old")
    reveal = tablet.receive_nonce(host.receive_request(tablet.request()))
    assert host.receive_reveal(reveal) == tablet.code
    assert (host.model, host.replaces, tablet.host_name) == ("OPD2305", "pad-old", "my-pc")
    paired = PairedKey("pad-02", bytes(range(32)))
    assert tablet.receive_result(host.result(paired)) == paired


def test_a_nonce_other_than_the_committed_one_is_refused():
    host, tablet, other = HostPairing(FP, "pc"), client(), client()
    nonce = host.receive_request(tablet.request())
    with pytest.raises(ProtocolError) as info:
        host.receive_reveal(other.receive_nonce(nonce))
    assert info.value.code == "pairing_failed"


def test_a_man_in_the_middle_shows_different_codes():
    """He relays every message but must present his own certificate to the tablet."""
    host = HostPairing(FP, "pc", nonce=bytes([1]) * 32)
    tablet = client(fingerprint=bytes(32), nonce=bytes([2]) * 32)
    mallory = client(nonce=bytes([3]) * 32)
    nonce = host.receive_request(mallory.request())
    host_code = host.receive_reveal(mallory.receive_nonce(nonce))
    tablet.receive_nonce(nonce)
    assert tablet.code != host_code


def test_reveal_before_request_is_refused():
    tablet = client()
    reveal = tablet.receive_nonce(HostPairing(FP, "pc").receive_request(tablet.request()))
    with pytest.raises(ProtocolError):
        HostPairing(FP, "pc").receive_reveal(reveal)


@pytest.mark.parametrize("change", [{"commitment": "AAAA"}, {"protocol": {"major": 2}}])
def test_bad_requests(change):
    with pytest.raises(ProtocolError):
        HostPairing(FP, "pc").receive_request(client().request() | change)


def test_a_short_key_is_refused():
    with pytest.raises(ProtocolError):
        ClientPairing.receive_result({"type": "pair_result", "key_id": "p", "key": "AAAA"})
