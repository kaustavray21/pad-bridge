"""Command-line entry point: ``padbridge`` or ``python -m padbridge``."""

from __future__ import annotations

import argparse
import json
import logging
import platform
import sys
from collections.abc import Sequence
from pathlib import Path

from padbridge import PROTOCOL_MAJOR, PROTOCOL_MINOR, __version__
from padbridge.config import (
    ENCODERS,
    LOG_FORMATS,
    LOG_LEVELS,
    Config,
    ConfigError,
    load_config,
    with_overrides,
)
from padbridge.logging_setup import configure_logging

log = logging.getLogger("padbridge.cli")


def version_string() -> str:
    return f"padbridge {__version__} (protocol {PROTOCOL_MAJOR}.{PROTOCOL_MINOR})"


def build_parser() -> argparse.ArgumentParser:
    # Shared options are accepted before or after the subcommand. SUPPRESS keeps a
    # subparser's unset default from overwriting a value given before it.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", type=Path, default=argparse.SUPPRESS, help="TOML config file")
    common.add_argument("--log-level", choices=LOG_LEVELS, default=argparse.SUPPRESS)
    common.add_argument("--log-format", choices=LOG_FORMATS, default=argparse.SUPPRESS)

    parser = argparse.ArgumentParser(
        prog="padbridge", description="PadBridge host", parents=[common]
    )
    parser.add_argument("--version", action="version", version=version_string())
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("version", help="print version")
    sub.add_parser("config", parents=[common], help="print the effective configuration as JSON")
    run = sub.add_parser("run", parents=[common], help="start the host")
    run.add_argument("--port", type=int)
    run.add_argument("--serial", dest="adb_serial", help="ADB serial of the tablet")
    run.add_argument("--width", dest="video_width", type=int)
    run.add_argument("--height", dest="video_height", type=int)
    run.add_argument("--fps", dest="video_fps", type=int)
    run.add_argument("--bitrate-kbps", dest="video_bitrate_kbps", type=int)
    run.add_argument("--encoder", dest="video_encoder", choices=ENCODERS)
    return parser


def resolve_config(args: argparse.Namespace) -> Config:
    path = getattr(args, "config", None)
    config = load_config(path, required=path is not None)
    overrides = {k: v for k, v in vars(args).items() if k not in ("command", "config")}
    return with_overrides(config, **overrides)


def run(config: Config) -> int:
    log.info(
        "host starting",
        extra={
            "fields": {
                "version": __version__,
                "protocol": f"{PROTOCOL_MAJOR}.{PROTOCOL_MINOR}",
                "python": platform.python_version(),
                "bind": f"{config.bind_host}:{config.port}",
                "video": f"{config.video.width}x{config.video.height}@{config.video.fps}",
                "encoder": config.video.encoder,
            }
        },
    )
    # Transport, display, capture, and input services are added in P1.3-P1.9.
    log.info("no host services implemented yet; exiting")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    command = args.command or "version"
    if command == "version":
        print(version_string())
        return 0
    try:
        config = resolve_config(args)
    except ConfigError as exc:
        print(f"padbridge: config error: {exc}", file=sys.stderr)
        return 2
    if command == "config":
        print(json.dumps(config.to_dict(), indent=2))
        return 0
    configure_logging(config.log_level, config.log_format)
    return run(config)
