#!/usr/bin/env python3
"""Report host prerequisites for PadBridge. Read-only; never changes system state."""

from __future__ import annotations

import os
import shutil
import subprocess

GST_ELEMENTS = [
    ("pipewiresrc", "PipeWire capture"),
    ("vah264enc", "VA-API hardware H.264 encode"),
    ("x264enc", "software H.264 fallback"),
    ("h264parse", "H.264 parser"),
]


def run(cmd: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    return proc.returncode, proc.stdout + proc.stderr


def report(ok: bool, label: str, detail: str = "") -> bool:
    mark = "ok  " if ok else "MISS"
    print(f"[{mark}] {label}" + (f" - {detail}" if detail else ""))
    return ok


def main() -> int:
    results = []
    session = os.environ.get("XDG_SESSION_TYPE", "unknown")
    results.append(report(session == "wayland", "Wayland session", session))
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "unknown")
    results.append(report("GNOME" in desktop, "GNOME desktop", desktop))

    if shutil.which("adb"):
        _, out = run(["adb", "devices"])
        states = [ln.split()[1] for ln in out.splitlines()[1:] if len(ln.split()) == 2]
        results.append(
            report("device" in states, "ADB tablet authorised", ",".join(states) or "none")
        )
    else:
        results.append(report(False, "adb installed"))

    for element, label in GST_ELEMENTS:
        code, _ = run(["gst-inspect-1.0", element])
        results.append(report(code == 0, f"GStreamer {element}", label))

    if shutil.which("vainfo"):
        _, out = run(["vainfo"])
        enc = "VAProfileH264High" in out and "VAEntrypointEncSlice" in out
        results.append(report(enc, "VA-API H.264 encode entrypoint"))
    else:
        results.append(report(False, "vainfo installed"))

    missing = results.count(False)
    print(f"\n{len(results) - missing}/{len(results)} checks passed")
    return 0 if missing == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
