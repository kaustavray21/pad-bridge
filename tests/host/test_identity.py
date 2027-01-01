import contextlib
import hashlib
import ssl

import pytest
from padbridge.platform import WINDOWS

pytest.importorskip("cryptography")

from padbridge.transport.identity import load_or_create


def test_identity_is_private_and_stable(tmp_path):
    path = tmp_path / "state" / "tls-identity.pem"
    first = load_or_create(path)
    assert WINDOWS or path.stat().st_mode & 0o777 == 0o600
    assert load_or_create(path) == first
    assert len(first.fingerprint) == 32
    assert [p.name for p in path.parent.iterdir()] == ["tls-identity.pem"]


def test_every_host_gets_its_own_identity(tmp_path):
    a, b = load_or_create(tmp_path / "a.pem"), load_or_create(tmp_path / "b.pem")
    assert a.fingerprint != b.fingerprint


def test_fingerprint_is_the_hash_of_the_served_certificate(tmp_path):
    identity = load_or_create(tmp_path / "id.pem")
    server_in, server_out = ssl.MemoryBIO(), ssl.MemoryBIO()
    client_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client_context.check_hostname, client_context.verify_mode = False, ssl.CERT_NONE
    server = identity.server_context().wrap_bio(server_in, server_out, server_side=True)
    client = client_context.wrap_bio(server_out, server_in)
    for _ in range(4):
        for side in (client, server):
            with contextlib.suppress(ssl.SSLWantReadError):
                side.do_handshake()
    der = client.getpeercert(binary_form=True)
    assert hashlib.sha256(der).digest() == identity.fingerprint


@pytest.mark.skipif(WINDOWS, reason="no mode bits")
def test_a_readable_or_broken_file_is_refused_not_replaced(tmp_path):
    path = tmp_path / "id.pem"
    load_or_create(path)
    path.chmod(0o644)
    with pytest.raises(PermissionError):
        load_or_create(path)
    path.chmod(0o600)
    path.write_text("broken")
    with pytest.raises(ValueError):
        load_or_create(path)
    assert path.read_text() == "broken"
