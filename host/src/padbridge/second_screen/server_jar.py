"""scrcpy's server, which PadBridge runs on the tablet for the second screen (exp-006).

scrcpy (Apache-2.0, https://github.com/Genymobile/scrcpy) runs as the adb shell user, which
may create trusted displays, inject input, and capture sound; ordinary apps may not. The
file is downloaded once, pinned to one release and checked against its published SHA-256,
and never committed to this repository.
"""

from __future__ import annotations

import hashlib
import os
import urllib.request
from pathlib import Path

VERSION = "5.0.1"
URL = f"https://github.com/Genymobile/scrcpy/releases/download/v{VERSION}/scrcpy-server-v{VERSION}"
SHA256 = "764eb6f79811d5211fe9df341120882ba9994c7a61b897d7bf3fb662e53bc536"
MAX_SIZE = 4 * 1024 * 1024


def default_path() -> Path:
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return data / "padbridge" / f"scrcpy-server-v{VERSION}"


def verified(path: Path | None = None) -> Path | None:
    """The server file if present and intact, else None."""
    path = path or default_path()
    try:
        data = path.read_bytes()
    except OSError:
        return None
    return path if hashlib.sha256(data).hexdigest() == SHA256 else None


def fetch(path: Path | None = None, url: str = URL) -> Path:
    """Download and verify the server; raises ValueError on a checksum mismatch."""
    path = path or default_path()
    if verified(path):
        return path
    request = urllib.request.Request(url, headers={"User-Agent": "padbridge"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read(MAX_SIZE + 1)
    if len(data) > MAX_SIZE or hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("downloaded scrcpy server does not match the pinned checksum")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(path)
    return path
