"""Host configuration: defaults, optional TOML file, then CLI overrides.

Secrets (pairing keys) are never stored here; they live in a separate
0600 file introduced with pairing in a later commit.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import tomllib
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path
from typing import Any

from padbridge import platform
from padbridge.encode.probe import LINUX_ENCODERS, WINDOWS_ENCODERS

DEFAULT_PORT = 27200
DEFAULT_WIRELESS_PORT = 27201
MAX_NAME_BYTES = 63  # the limit of a DNS-SD service name
LOG_LEVELS = ("debug", "info", "warning", "error")
LOG_FORMATS = ("text", "json")
ENCODERS = ("auto", *dict.fromkeys(LINUX_ENCODERS + WINDOWS_ENCODERS))
SOURCES = ("virtual", "test")


class ConfigError(ValueError):
    """Raised when configuration is missing, malformed, or unsafe."""


def default_config_path() -> Path:
    return platform.config_dir() / "config.toml"


@dataclass(frozen=True)
class VideoConfig:
    # 1792x1280 is the OnePlus Pad Go's 1.4:1 shape (2408x1720 panel): no letterbox and a
    # 1.34x upscale instead of 1.88x for 1280x720. The width is a multiple of 128, which
    # the VA (vapostproc) path needs; 1680x1200 came out garbled there.
    width: int = 1792
    height: int = 1280
    fps: int = 30
    bitrate_kbps: int = 16000
    encoder: str = "auto"
    source: str = "virtual"
    cursor: str = "embedded"  # embedded | hidden | metadata (Mutter cursor-mode)


@dataclass(frozen=True)
class Config:
    name: str = ""  # what devices call this PC; empty: its hostname
    bind_host: str = "127.0.0.1"
    port: int = DEFAULT_PORT
    wireless_port: int = DEFAULT_WIRELESS_PORT
    wireless_interface: str | None = None  # default: every physical interface
    adb_serial: str | None = None
    android_package: str = "local.padbridge.client.debug"
    launch_tablet_app: bool = True
    log_level: str = "info"
    log_format: str = "text"
    video: VideoConfig = field(default_factory=VideoConfig)

    def validate(self) -> Config:
        if len(self.name.encode()) > MAX_NAME_BYTES or not self.name.isprintable():
            raise ConfigError(f"name must be one line of at most {MAX_NAME_BYTES} bytes")
        try:
            loopback = ipaddress.ip_address(self.bind_host).is_loopback
        except ValueError:
            loopback = False
        if not loopback:
            raise ConfigError(
                f"bind_host {self.bind_host!r} is not a loopback address; "
                "plain connections must stay on loopback (see protocol/PROTOCOL.md §1)"
            )
        if not 1024 <= self.port <= 65535:
            raise ConfigError(f"port {self.port} must be in 1024-65535")
        if not 1024 <= self.wireless_port <= 65535 or self.wireless_port == self.port:
            raise ConfigError(
                f"wireless_port {self.wireless_port} must be in 1024-65535 and not equal port"
            )
        if self.log_level not in LOG_LEVELS:
            raise ConfigError(f"log_level must be one of {LOG_LEVELS}")
        if self.log_format not in LOG_FORMATS:
            raise ConfigError(f"log_format must be one of {LOG_FORMATS}")
        v = self.video
        if v.cursor not in ("embedded", "hidden", "metadata"):
            raise ConfigError("video.cursor must be embedded, hidden, or metadata")
        if v.source not in SOURCES:
            raise ConfigError(f"video.source must be one of {SOURCES}")
        if v.encoder not in ENCODERS:
            raise ConfigError(f"video.encoder must be one of {ENCODERS}")
        for name in ("width", "height"):
            value = getattr(v, name)
            if not 320 <= value <= 4096 or value % 2:
                raise ConfigError(f"video.{name} {value} must be an even number in 320-4096")
        if not 1 <= v.fps <= 120:
            raise ConfigError("video.fps must be in 1-120")
        if not 500 <= v.bitrate_kbps <= 100_000:
            raise ConfigError("video.bitrate_kbps must be in 500-100000")
        return self

    def window_settings(self) -> dict[str, Any]:
        """What the window can change. The host reports its own, which shows if a restart is due."""
        v = self.video
        return {"name": self.name, "width": v.width, "height": v.height,
                "fps": v.fps, "bitrate_kbps": v.bitrate_kbps}  # fmt: skip

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _build(cls: type, data: dict[str, Any], section: str) -> Any:
    known = {f.name: f for f in fields(cls)}
    unknown = sorted(set(data) - set(known))
    if unknown:
        raise ConfigError(f"unknown {section or 'top-level'} key(s): {', '.join(unknown)}")
    values: dict[str, Any] = {}
    for key, raw in data.items():
        if key == "video":
            if not isinstance(raw, dict):
                raise ConfigError("[video] must be a table")
            values[key] = _build(VideoConfig, raw, "video")
            continue
        default = getattr(cls(), key)
        expected = type(default) if default is not None else str
        if (expected is int and isinstance(raw, bool)) or not isinstance(raw, expected):
            raise ConfigError(
                f"{section + '.' if section else ''}{key} must be {expected.__name__}"
            )
        values[key] = raw
    return cls(**values)


def load_config(path: Path | None = None, *, required: bool = False) -> Config:
    """Load config from TOML. A missing default file yields defaults."""
    path = path or default_config_path()
    if not path.exists():
        if required:
            raise ConfigError(f"config file not found: {path}")
        return Config().validate()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    return _build(Config, data, "").validate()


def save_settings(changes: dict[str, str | int], path: Path | None = None) -> Config:
    """Write settings such as ``name`` or ``video.fps`` into the TOML file, keeping its other
    lines and comments. Raises ConfigError, and changes nothing, if the result is not valid."""
    path = path or default_config_path()
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        wanted = tomllib.loads(text)
        lines = text.splitlines()
        for name, value in changes.items():
            section, _, key = name.rpartition(".")
            (wanted.setdefault(section, {}) if section else wanted)[key] = value
            _set_line(lines, section, key, json.dumps(value, ensure_ascii=False))
        text = "\n".join(lines) + "\n"
        # Editing lines cannot handle every way to write TOML, so check what came out.
        if tomllib.loads(text) != wanted:
            raise ConfigError(f"{path} is written in a way Konkatter cannot change; edit it there")
        config = _build(Config, wanted, "").validate()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.{os.getpid()}")
        temporary.write_text(text, encoding="utf-8")
        platform.replace(temporary, path)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    return config


def _set_line(lines: list[str], section: str, key: str, value: str) -> None:
    headers = [i for i, line in enumerate(lines) if line.lstrip().startswith("[")]
    start, end = 0, headers[0] if headers else len(lines)
    if section:
        header = re.compile(rf"\s*\[\s*{re.escape(section)}\s*\]\s*(#.*)?$")
        at = next((i for i in headers if header.match(lines[i])), None)
        if at is None:
            lines += [""] * bool(lines) + [f"[{section}]"]
            at = len(lines) - 1
        start, end = at + 1, next((i for i in headers if i > at), len(lines))
    for i in range(start, end):
        if re.match(rf"\s*{re.escape(key)}\s*=", lines[i]):
            lines[i] = f"{key} = {value}"
            return
    lines.insert(start, f"{key} = {value}")


def with_overrides(config: Config, **overrides: Any) -> Config:
    """Apply CLI overrides; None means 'not given'."""
    top = {k: v for k, v in overrides.items() if v is not None and not k.startswith("video_")}
    video = {k[6:]: v for k, v in overrides.items() if v is not None and k.startswith("video_")}
    return replace(config, **top, video=replace(config.video, **video)).validate()
