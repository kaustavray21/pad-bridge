"""The tablet's camera as a camera of this PC (PROTOCOL.md §7.10), on Linux.

The host starts ``padbridge camera`` as its own process, like the mirror's viewer and with the
same pipe protocol. It decodes the tablet's video into a v4l2loopback device, which browsers and
meeting apps list as a camera. The picture always has one size, because apps cannot follow a
change; an upright one gets black sides.
"""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

from padbridge import platform

NAME = "PadBridge Camera"  # v4l2loopback's card_label
WIDTH, HEIGHT = 1280, 720
CLASS = Path("/sys/class/video4linux")
MISSING = "The PC has no PadBridge camera yet. Its setup is in the README."


def device(root: Path = CLASS) -> str | None:
    """The loopback device that is PadBridge's, if the PC has one."""
    for name in sorted(root.glob("video*/name")):
        try:
            if name.read_text().strip() == NAME:
                return f"/dev/{name.parent.name}"
        except OSError:
            continue
    return None


def problem() -> str | None:
    """Why the camera cannot start now, in words for the tablet."""
    return None if device() else MISSING


def command(rotation: str, decoder: str, _interactive: bool = False) -> list[str]:
    return platform.self_command("camera", "--rotate", rotation, "--decoder", decoder)


FLIPS = {0: "none", 90: "clockwise", 180: "rotate-180", 270: "counterclockwise"}


def pipeline_description(target: str, rotation: int = 0) -> str:
    return (
        "appsrc name=src is-live=true format=time do-timestamp=true "
        "caps=video/x-h264,stream-format=byte-stream,alignment=au "
        "! h264parse ! avdec_h264 max-threads=2 name=dec "
        "! queue max-size-buffers=2 leaky=downstream ! videoconvert "
        f"! videoflip method={FLIPS[rotation]} "
        "! videoscale add-borders=true "
        f"! video/x-raw,format=YUY2,width={WIDTH},height={HEIGHT},pixel-aspect-ratio=1/1 "
        f"! v4l2sink name=sink device={target} sync=false"
    )


def run(rotation: int = 0) -> int:  # pragma: no cover - needs the kernel module
    from padbridge.mirror.viewer import emit, read_units

    target = device()
    if target is None:
        emit(f"error {MISSING}")
        return 1
    import gi

    gi.require_version("Gst", "1.0")
    from gi.repository import GLib, Gst

    Gst.init(None)
    pipeline = Gst.parse_launch(pipeline_description(target, rotation))
    loop, code = GLib.MainLoop(), [0]

    def quit_with(value: int, line: str | None = None) -> bool:
        if line:
            emit(line)
        code[0] = value
        loop.quit()
        return False

    def first(_pad, _info):
        emit(f"showing {WIDTH}x{HEIGHT}")
        return Gst.PadProbeReturn.REMOVE

    def on_error(_bus, message) -> None:
        quit_with(1, f"error {message.parse_error()[0].message}")

    def feed() -> None:
        src = pipeline.get_by_name("src")
        stdin = os.fdopen(sys.stdin.fileno(), "rb", buffering=0, closefd=False)
        try:
            for unit in read_units(stdin):
                src.emit("push-buffer", Gst.Buffer.new_wrapped(unit))
        except (ValueError, OSError) as exc:
            GLib.idle_add(quit_with, 1, f"error input: {exc}")
            return
        GLib.idle_add(quit_with, 0)  # the host closed the pipe: the camera is off

    sink = pipeline.get_by_name("sink")
    sink.get_static_pad("sink").add_probe(Gst.PadProbeType.BUFFER, first)
    bus = pipeline.get_bus()
    bus.add_signal_watch()
    bus.connect("message::error", on_error)
    pipeline.set_state(Gst.State.PLAYING)
    threading.Thread(target=feed, name="camera-feed", daemon=True).start()
    emit("ready")
    loop.run()
    pipeline.set_state(Gst.State.NULL)
    return code[0]
