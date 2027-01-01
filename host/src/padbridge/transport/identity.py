"""The host's TLS identity for the local network (PROTOCOL.md §1.1).

One self-signed certificate, made once. Clients pin its fingerprint, so replacing the file
means pairing every device again. The private key lives in a 0600 file next to the pairing
keys and is never logged.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import ssl
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from padbridge.pairing import default_state_dir
from padbridge.platform import is_private


@dataclass(frozen=True)
class Identity:
    path: Path
    fingerprint: bytes  # SHA-256 of the DER certificate

    def server_context(self) -> ssl.SSLContext:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2  # Android 8 and 9 have no TLS 1.3
        context.load_cert_chain(self.path)
        return context


def default_identity_path() -> Path:
    return default_state_dir() / "tls-identity.pem"


def load_or_create(path: Path | None = None) -> Identity:
    """Raises OSError or ValueError if the file is unusable; it is never replaced silently."""
    path = path or default_identity_path()
    if not path.exists():
        _create(path)
    if not is_private(path):
        raise PermissionError(f"{path} must not be readable by other users (chmod 600)")
    pem = path.read_text()
    start = pem.find("-----BEGIN CERTIFICATE-----")
    if start < 0:
        raise ValueError(f"{path} has no certificate")
    der = ssl.PEM_cert_to_DER_cert(pem[start:].strip())
    return Identity(path, hashlib.sha256(der).digest())


def _create(path: Path) -> None:
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
    except ImportError:
        raise OSError("wireless needs the python3-cryptography package") from None
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "PadBridge")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365 * 30))  # pinned: the date means nothing
        .sign(key, hashes.SHA256())
    )
    data = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ) + cert.public_bytes(serialization.Encoding.PEM)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Written aside and linked into place, so a crash or a second process never leaves half
    # a file and never replaces an identity that devices already pinned.
    temporary = path.with_name(f"{path.name}.{os.getpid()}")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        with contextlib.suppress(FileExistsError):
            os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
