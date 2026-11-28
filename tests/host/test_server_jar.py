"""The second screen's scrcpy server is only used when it matches the pinned checksum."""

import hashlib

import pytest
from padbridge.second_screen import server_jar


def test_verified_needs_the_exact_file(tmp_path, monkeypatch):
    path = tmp_path / "server"
    assert server_jar.verified(path) is None
    path.write_bytes(b"not the server")
    assert server_jar.verified(path) is None
    monkeypatch.setattr(server_jar, "SHA256", hashlib.sha256(b"not the server").hexdigest())
    assert server_jar.verified(path) == path


def test_fetch_rejects_a_mismatch(tmp_path):
    source = tmp_path / "evil"
    source.write_bytes(b"evil")
    with pytest.raises(ValueError):
        server_jar.fetch(tmp_path / "out", url=source.as_uri())
    assert not (tmp_path / "out").exists()


def test_fetch_keeps_a_verified_download(tmp_path, monkeypatch):
    source = tmp_path / "good"
    source.write_bytes(b"good server")
    monkeypatch.setattr(server_jar, "SHA256", hashlib.sha256(b"good server").hexdigest())
    out = server_jar.fetch(tmp_path / "dir" / "server", url=source.as_uri())
    assert out.read_bytes() == b"good server"
