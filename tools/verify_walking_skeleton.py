"""P1.10 walking-skeleton verification (see docs/P1.10_CHECKLIST.md).

    .venv/bin/python tools/verify_walking_skeleton.py            # read-only
    .venv/bin/python tools/verify_walking_skeleton.py --pair     # also replaces the pairing key

Replugs are timed from the kernel's USB enumeration (cable in) to the host's new session,
so the time the cable was out never counts as reconnect time. Output has no key or serial.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import io
import json
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from padbridge import cli
from padbridge.app import TABLET_ACTIVITY, UNPLUG_GRACE, default_status_path
from padbridge.config import Config
from padbridge.pairing import KeyStore
from padbridge.protocol.framing import FrameDecoder, encode_frame
from padbridge.protocol.handshake import ClientHandshake
from padbridge.protocol.messages import decode_message, encode_message
from padbridge.transport.adb import Adb

MODEL = "OPD2305"
TARGET_S = 5.0
REENUMERATION_S = 2.0  # a shorter outage before any session is a USB mode switch
Event = tuple[float, str]


@dataclass
class Replug:
    out_at: float
    in_at: float
    session_at: float | None = None
    monitor_removed: bool = False

    @property
    def long(self) -> bool:
        return self.in_at - self.out_at > UNPLUG_GRACE + 2  # grace + one poll

    @property
    def reconnect_s(self) -> float | None:
        return None if self.session_at is None else self.session_at - self.in_at

    @property
    def passed(self) -> bool:
        took = self.reconnect_s
        monitor_ok = self.monitor_removed if self.long else True
        if self.in_at - self.out_at < UNPLUG_GRACE - 1:
            monitor_ok = not self.monitor_removed
        return took is not None and took <= TARGET_S and monitor_ok


def find_replugs(kernel: list[Event], host: list[Event], model: str = MODEL) -> list[Replug]:
    tablet_ports: set[str] = set()
    enumerated: dict[str, float] = {}
    out: dict[str, float] = {}
    found: list[Replug] = []
    for at, text in kernel:
        match = re.match(r"usb ([\d.-]+): (.*)", text)
        if not match:
            continue
        port, what = match.groups()
        if re.match(r"new \S+ .*USB device number", what):
            enumerated[port] = at
        elif what == f"Product: {model}":
            tablet_ports.add(port)
            if out:
                out_at = out.popitem()[1]
                in_at = enumerated.get(port, at)
                if found and in_at - out_at < REENUMERATION_S:
                    prev = found[-1]
                    if (
                        not any(prev.in_at <= t < out_at for t, m in host if m == "session started")
                        and out_at - prev.in_at < TARGET_S
                    ):
                        continue
                found.append(Replug(out_at, in_at))
        elif what.startswith("USB disconnect") and port in tablet_ports:
            tablet_ports.discard(port)
            out[port] = at
    for index, plug in enumerate(found):
        until = found[index + 1].out_at if index + 1 < len(found) else float("inf")
        for at, message in host:
            if message == "video stopped" and plug.out_at <= at < plug.in_at:
                plug.monitor_removed = True
            if message == "session started" and plug.in_at <= at < until:
                plug.session_at = at
                break
    return found


def journal(*args: str) -> list[Event]:
    out = subprocess.run(
        ["journalctl", "--no-pager", "-o", "json", *args], capture_output=True, text=True
    ).stdout
    events = []
    for line in out.splitlines():
        entry = json.loads(line)
        text = entry.get("MESSAGE")
        if not isinstance(text, str):
            continue
        if text.startswith("{"):
            with contextlib.suppress(ValueError):
                text = json.loads(text).get("msg", text)
        events.append((int(entry["__REALTIME_TIMESTAMP"]) / 1e6, text))
    return events


def snapshot() -> dict[str, Any]:
    try:
        return json.loads(default_status_path().read_text())
    except (OSError, ValueError):
        return {}


def healthy(snap: dict[str, Any]) -> bool:
    parts = snap.get("components", {})
    return bool(snap.get("session")) and all(
        parts.get(key, {}).get("state") == "ok"
        for key in ("display", "capture", "encoder", "input")
    )


async def key_is_refused(port: int, key_id: str, key: bytes) -> bool:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    decoder = FrameDecoder()

    async def receive() -> dict[str, Any]:
        while True:
            chunk = await asyncio.wait_for(reader.read(65536), 5)
            if not chunk:
                return {}
            if frames := decoder.feed(chunk):
                return decode_message(frames[0])

    try:
        hello = ClientHandshake(
            key_id, key, capabilities=["video.h264"],
            app_version="verify", model="verify", android_sdk=34,
        ).receive_challenge(await receive())  # fmt: skip
        writer.write(encode_frame(encode_message(hello)))
        return (await receive()).get("code") == "auth_failed"
    finally:
        writer.close()


def decoder_starts(adb: Adb) -> list[str]:
    log = adb._run("logcat", "-d", "-v", "time", "-s", "PadBridge:I")
    return [line for line in log.splitlines() if "decoder started" in line]


def check_pairing(config: Config) -> list[tuple[str, bool]]:
    store = KeyStore()
    old = [(key_id, store.get(key_id)) for key_id in store.key_ids()]
    before = snapshot()
    if not healthy(before):
        return [("healthy session before pairing", False)]
    with contextlib.redirect_stdout(io.StringIO()):  # it prints the key id
        paired = cli.pair(config, config.android_package) == 0
    if not paired:
        return [("pairing delivered to the app", False)]
    ids = store.key_ids()
    results = [("exactly one key stored, and it is new", len(ids) == 1 and ids != [old[0][0]])]
    adb = Adb(serial=config.adb_serial)
    adb.select_device()
    starts = decoder_starts(adb)
    adb._run("shell", "am", "force-stop", config.android_package)
    adb.start_activity(f"{config.android_package}/{TABLET_ACTIVITY}")
    started = time.monotonic()
    connected = False
    while time.monotonic() - started < 10 and not connected:
        time.sleep(0.25)
        session = snapshot().get("session") or {}
        connected = session.get("key_id") in ids
    took = time.monotonic() - started
    results.append((f"app reconnected with the new key ({took:.1f} s)", connected))
    time.sleep(3)
    results.append(("all components ok", healthy(snapshot())))
    after = decoder_starts(adb)
    results.append(("tablet decoder started", bool(after) and after[-1:] != starts[-1:]))
    port = before["transport"]["host_port"]
    key_id, key = old[0]
    results.append(("old key refused", asyncio.run(key_is_refused(port, key_id, key))))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="P1.10 walking-skeleton verification")
    parser.add_argument(
        "--since",
        type=datetime.fromisoformat,
        default=datetime.now().replace(hour=0, minute=0, second=0, microsecond=0),
        help="judge replugs from this ISO date/time (default: today)",
    )
    parser.add_argument("--pair", action="store_true", help="replace the pairing key and verify")
    args = parser.parse_args()

    results = [("session up, all components ok", healthy(snapshot()))]
    # Always read the whole boot: the tablet's port is only named when it was plugged in.
    history = find_replugs(journal("-k"), journal("--user", "-b", "-u", "padbridge"))
    plugs = [plug for plug in history if plug.out_at >= args.since.timestamp()]
    for plug in plugs:
        took = plug.reconnect_s
        label = (
            f"replug {datetime.fromtimestamp(plug.out_at):%m-%d %H:%M:%S}: "
            f"out {plug.in_at - plug.out_at:.1f} s, "
            + ("no session" if took is None else f"back in {took:.1f} s")
            + (", monitor removed" if plug.monitor_removed else ", monitor kept")
        )
        results.append((label, plug.passed))
    for name, wanted in (("short", False), ("long", True)):
        seen = any(p.long is wanted and p.passed for p in plugs)
        results.append((f"a passing {name} replug is on record", seen))
    if args.pair:
        from padbridge.config import load_config

        results += check_pairing(load_config())
    for label, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}  {label}")
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())
