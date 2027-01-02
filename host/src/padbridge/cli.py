"""Command-line entry point: ``padbridge`` or ``python -m padbridge``."""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import logging
import os
import platform
import re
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
from padbridge.pairing import KeyStore
from padbridge.platform import WINDOWS, own_gstreamer_list
from padbridge.transport.adb import Adb, AdbError

log = logging.getLogger("padbridge.cli")

DEFAULT_PACKAGE = "local.padbridge.client.debug"
PAIRING_RECEIVER = "local.padbridge.client.PairingReceiver"
RESULT_OK = -1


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
        prog="padbridge", description="Konkatter host", parents=[common]
    )
    parser.add_argument("--version", action="version", version=version_string())
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("version", help="print version")
    sub.add_parser("config", parents=[common], help="print the effective configuration as JSON")
    status = sub.add_parser(
        "status", parents=[common], help="show host, session, and component status"
    )
    status.add_argument("--json", action="store_true", help="print the raw status snapshot")
    run = sub.add_parser("run", parents=[common], help="start the host")
    run.add_argument("--port", type=int)
    run.add_argument("--serial", dest="adb_serial", help="ADB serial of the tablet")
    run.add_argument("--width", dest="video_width", type=int)
    run.add_argument("--height", dest="video_height", type=int)
    run.add_argument("--fps", dest="video_fps", type=int)
    run.add_argument("--bitrate-kbps", dest="video_bitrate_kbps", type=int)
    run.add_argument("--encoder", dest="video_encoder", choices=ENCODERS)
    run.add_argument("--source", dest="video_source", choices=("virtual", "test"))
    run.add_argument("--no-adb", action="store_true", help="do not manage adb reverse (testing)")
    run.add_argument("--no-display", action="store_true", help="do not create a virtual monitor")
    gui = sub.add_parser("gui", help="open the Konkatter control window")
    if WINDOWS:
        gui.add_argument("--hidden", action="store_true", help="only show the tray icon")
    sub.add_parser(
        "fetch-display-server",
        help="download scrcpy's server (pinned, checksum-verified) for the second screen",
    )
    camera_setup = sub.add_parser("camera-setup", help="set up Konkatter's cameras on this PC")
    if WINDOWS:
        actions = ("install", "remove")
        camera_setup.add_argument("camera_action", choices=actions, nargs="?", default="install")
    sub.add_parser("camera", help="run the PC's virtual cameras (used by the host)")
    viewer = sub.add_parser("viewer", help="show a mirror stream from stdin (used by the host)")
    viewer.add_argument("--monitor", required=True, help="connector, e.g. HDMI-1")
    viewer.add_argument("--decoder", choices=("auto", "cpu"), default="auto")
    viewer.add_argument("--input", action="store_true", help="forward mouse and keyboard")
    if WINDOWS:
        sub.add_parser("loopback", help="write the PC's sound to stdout (used by the host)")
        sub.add_parser("play", help="play sound from stdin (used by the host)")
        driver = sub.add_parser("driver", help="set up the extra monitor (as administrator)")
        driver.add_argument("driver_action", choices=("install", "remove"))
        driver.add_argument(
            "--without-restore-point", action="store_true",
            help="install even when Windows makes no restore point first",
        )  # fmt: skip
    wireless = sub.add_parser("wireless", help="turn connections over the local network on or off")
    wireless.add_argument("switch", choices=("on", "off", "status"))
    desktop = sub.add_parser("desktop", help="add Konkatter to the application grid")
    desktop.add_argument("desktop_action", choices=("install",))
    service = sub.add_parser("service", help="run the host automatically at login (systemd user)")
    service.add_argument("action", choices=("install", "uninstall", "status"))
    pair = sub.add_parser("pair", parents=[common], help="pair a device over USB or wirelessly")
    pair.add_argument(
        "--wireless", action="store_true", help="pair over the local network by comparing a code"
    )
    pair.add_argument("--serial", dest="adb_serial", help="ADB serial of the tablet")
    pair.add_argument("--package", default=DEFAULT_PACKAGE, help="Android application ID")
    return parser


def resolve_config(args: argparse.Namespace) -> Config:
    path = getattr(args, "config", None)
    config = load_config(path, required=path is not None)
    skip = {"command", "config", "no_adb", "no_display", "package", "json", "action",
            "desktop_action", "switch", "wireless"}  # fmt: skip
    overrides = {k: v for k, v in vars(args).items() if k not in skip}
    return with_overrides(config, **overrides)


def run(config: Config, *, use_adb: bool = True, use_display: bool = True) -> int:
    from padbridge.app import run_host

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
    from padbridge.app import AlreadyRunning, single_instance

    try:
        with single_instance():
            return asyncio.run(run_host(config, use_adb=use_adb, use_display=use_display))
    except AlreadyRunning as exc:
        log.error(str(exc))
        return 1


def host_fingerprint() -> list[tuple[str, str]]:
    """The certificate to pin, so a device paired over USB can also connect wirelessly."""
    from padbridge.transport.identity import load_or_create

    try:
        return [("host_fp", load_or_create().fingerprint.hex())]
    except (OSError, ValueError) as exc:
        log.warning("paired for USB only", extra={"fields": {"detail": str(exc)}})
        return []


def host_label(chosen: str = "") -> list[tuple[str, str]]:
    """The PC's name for the app's list, if it is safe to pass through the tablet's shell."""
    from padbridge.transport.discovery import host_name

    name = host_name(chosen)
    return [("host_name", name)] if re.fullmatch(r"[A-Za-z0-9-]+", name) else []


def pair_wireless() -> int:
    """Open pairing on the running host and compare codes (PROTOCOL.md §5.5)."""
    from padbridge.control import PairingClient
    from padbridge.transport.lan import WirelessSwitch

    switch = WirelessSwitch()
    if not switch.on:
        switch.set(True)
        print("Wireless is now on.")
    try:
        client = PairingClient()
    except OSError as exc:
        print(f"padbridge: {exc}; start it first", file=sys.stderr)
        return 1
    try:
        for event in client.events():
            kind, detail = event.get("event"), event.get("detail", "")
            if kind == "open":
                print("In Konkatter on the device, open Devices and choose this PC.")
            elif kind == "code":
                code = f"{event['code'][:3]} {event['code'][3:]}"
                question = f"Does {event['device'] or 'the device'} show {code}? [y/N] "
                client.answer(input(question).strip().lower() in ("y", "yes"))
            elif kind == "failed":
                print(f"That attempt failed: {detail}. You can try again on the device.")
            elif kind == "paired":
                print(f"paired {event['key_id']} ({event['device']})")
                return 0
            elif kind == "closed":
                print(f"padbridge: pairing closed: {detail}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print()
        return 1
    finally:
        client.close()


def pair(config: Config, package: str, keystore: KeyStore | None = None) -> int:
    """Create a key and deliver it to the app over ADB (PROTOCOL.md §5.1)."""
    keystore = keystore or KeyStore()
    adb = Adb(serial=config.adb_serial)
    try:
        adb.select_device()
        key_id, key = keystore.create()
        result = adb.broadcast(
            f"{package}/{PAIRING_RECEIVER}",
            [
                ("key_id", key_id),
                ("key", base64.b64encode(key).decode()),
                *host_fingerprint(),
                *host_label(config.name),
            ],
        )
    except AdbError as exc:
        print(f"padbridge: pairing failed: {exc}", file=sys.stderr)
        return 1
    if result != RESULT_OK:
        print(
            f"padbridge: pairing failed: app did not accept the key (result={result}); "
            f"is {package} installed?",
            file=sys.stderr,
        )
        return 1
    keystore.save(key_id, key, device=adb.serial)
    print(f"paired {key_id}")
    return 0


def status(config: Config, as_json: bool) -> int:
    """Exit 0 when the host is running, 3 when it is not (like systemctl status)."""
    from padbridge.app import default_status_path
    from padbridge.diagnostics.report import format_report, host_running
    from padbridge.diagnostics.status import StatusFile
    from padbridge.encode.probe import probe_encoders
    from padbridge.pairing import default_state_dir

    running = host_running(default_state_dir() / "host.lock")
    snapshot = StatusFile(default_status_path()).read() if running else None
    if as_json:
        print(json.dumps({"running": running, "snapshot": snapshot}, indent=2))
        return 0 if running else 3
    offline: dict[str, object] = {}
    if not running:
        try:
            offline["paired_tablets"] = len(KeyStore().key_ids())
        except (OSError, ValueError) as exc:
            offline["paired_tablets"] = f"unreadable ({exc})"
        try:
            Adb(serial=config.adb_serial).select_device()
            offline["adb"] = "tablet connected"
        except AdbError as exc:
            offline["adb"] = str(exc)
        offline["encoders"] = probe_encoders()
    print(format_report(snapshot, running=running, offline=offline))
    return 0 if running else 3


def wireless_command(config: Config, action: str) -> int:
    from padbridge.app import default_status_path
    from padbridge.diagnostics.report import host_running
    from padbridge.diagnostics.status import StatusFile
    from padbridge.pairing import default_state_dir
    from padbridge.transport.lan import WirelessSwitch

    switch = WirelessSwitch()
    if action != "status":
        switch.set(action == "on")
    print(f"wireless is {'on' if switch.on else 'off'}")
    if not switch.on:
        return 0
    if action == "on" and WINDOWS:
        print("Allow Konkatter in Windows Firewall once, in Konkatter, Settings")
    elif action == "on":
        print(
            "If a firewall is active, allow the port once, for example:\n"
            f"  sudo ufw allow from 192.168.0.0/16 to any port {config.wireless_port} proto tcp"
        )
    elif host_running(default_state_dir() / "host.lock"):
        state = (StatusFile(default_status_path()).read() or {}).get("wireless") or {}
        print(f"{state.get('state', 'unknown')}  {state.get('detail', '')}".rstrip())
    else:
        print("the host is not running")
    return 0


def service_command(action: str) -> int:
    if WINDOWS:
        from padbridge.windows import service
    else:
        from padbridge.linux import service
    from padbridge.diagnostics.report import host_running
    from padbridge.pairing import default_state_dir

    if action == "status":
        enabled, active = service.is_enabled(), service.is_active()
        print(f"service {service.UNIT_NAME}: {'enabled' if enabled else 'not enabled'}, "
              f"{'running' if active else 'not running'}")  # fmt: skip
        return 0 if active else 3
    if action == "uninstall":
        removed = service.uninstall()
        print("service removed" if removed else "service was not installed")
        return 0
    if host_running(default_state_dir() / "host.lock") and not service.is_active():
        print(
            "padbridge: a host is already running outside the service; stop it first with\n"
            "  kill $(cat ~/.local/state/padbridge/host.lock)",
            file=sys.stderr,
        )
        return 1
    try:
        path = service.install()
    except RuntimeError as exc:
        print(f"padbridge: {exc}", file=sys.stderr)
        return 1
    logs = service.log_path() if WINDOWS else f"journalctl --user -u {service.UNIT_NAME} -f"
    print(f"installed and started {path}\nlogs: {logs}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    command = args.command or "version"
    if command == "version":
        print(version_string())
        return 0
    own_gstreamer_list(os.environ)
    if command == "service":
        return service_command(args.action)
    if command == "gui":
        if WINDOWS:
            from padbridge.windows.gui import main as windows_gui

            return windows_gui(hidden=args.hidden)
        from padbridge.linux.gui import main as gui_main

        return gui_main()
    if command == "fetch-display-server":
        from padbridge.second_screen import server_jar

        try:
            print(f"ready: {server_jar.fetch()}")
        except (OSError, ValueError) as exc:
            print(f"padbridge: {exc}", file=sys.stderr)
            return 1
        return 0
    if command in ("loopback", "play"):
        from padbridge.windows import loopback

        return loopback.capture() if command == "loopback" else loopback.play()
    if command == "driver":
        from padbridge.windows import driver

        return driver.main(args.driver_action, restore_point=not args.without_restore_point)
    if command == "camera-setup":
        if WINDOWS:
            from padbridge.windows.camera_setup import main as set_up

            return set_up(args.camera_action)
        from padbridge.linux.camera_setup import run as set_up_camera

        return set_up_camera()
    if command == "camera":
        if WINDOWS:
            from padbridge.windows.camera import run as run_camera
        else:
            from padbridge.camera import run as run_camera

        return run_camera()
    if command == "viewer":
        if WINDOWS:
            from padbridge.windows.viewer import run as run_viewer
        else:
            from padbridge.mirror.viewer import run as run_viewer

        return run_viewer(args.monitor, args.decoder, args.input)
    if command == "desktop":
        from padbridge.linux.gui import install_desktop_entry

        print(f"installed {install_desktop_entry()}")
        return 0
    try:
        config = resolve_config(args)
    except ConfigError as exc:
        print(f"padbridge: config error: {exc}", file=sys.stderr)
        return 2
    if command == "config":
        print(json.dumps(config.to_dict(), indent=2))
        return 0
    if command == "wireless":
        return wireless_command(config, args.switch)
    if command == "status":
        return status(config, args.json)
    configure_logging(config.log_level, config.log_format)
    if command == "pair" and args.wireless:
        return pair_wireless()
    if command == "pair":
        return pair(config, args.package)
    return run(config, use_adb=not args.no_adb, use_display=not args.no_display)
