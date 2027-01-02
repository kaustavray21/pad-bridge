"""Konkatter's cameras on this PC (PROTOCOL.md §7.10), on Linux: ``padbridge camera``.

Two v4l2loopback devices, which browsers list as cameras: one always shows the tablet's camera,
the other the tablet's or this PC's own, as the host decides. The process runs all the time,
because a device without a writer is not listed; it sleeps until an app reads one of them.

- stdin: as the mirror's viewer (length and bytes of an access unit); with the highest bit of
  the length set, the bytes are JSON: ``{"auto": "tablet"|"pc"|"none"}`` or ``{"rotate": 90}``.
- stdout: ``ready``, ``use auto 1``, ``use tablet 0``, ``showing``, ``error <detail>``.
"""

from __future__ import annotations

import contextlib
import json
import os
import select
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

NAMES = {"auto": "Konkatter Camera", "tablet": "Konkatter Tablet"}  # v4l2loopback's card_label
OLD_NAMES = {"auto": "PadBridge Camera", "tablet": "PadBridge Tablet"}  # set up before the rename
WIDTH, HEIGHT = 1280, 720
CLASS = Path("/sys/class/video4linux")
MISSING = "The PC has no Konkatter camera yet. Its setup is in the README."
HEADER = struct.Struct("!I")
CONTROL = 0x80000000
FLIPS = {0: "none", 90: "clockwise", 180: "rotate-180", 270: "counterclockwise"}
RAW = f"video/x-raw,format=YUY2,width={WIDTH},height={HEIGHT},framerate=30/1,pixel-aspect-ratio=1/1"

# v4l2loopback's own event: how many programs read the device
SUBSCRIBE, DEQUEUE = 0x4020565A, 0x80885659
USAGE, SEND_INITIAL = 0x08000000 + 0x08E00000 + 1, 1
EVENT = struct.Struct("=I4xI")


def devices(root: Path = CLASS) -> dict[str, str]:
    """Konkatter's loopback devices, by what they show."""
    found = {}
    for name in sorted(root.glob("video*/name")):
        with contextlib.suppress(OSError):
            label = name.read_text().strip()
            for kind in NAMES:
                if label in (NAMES[kind], OLD_NAMES[kind]):
                    found[kind] = f"/dev/{name.parent.name}"
    return found


def old_names(root: Path = CLASS) -> bool:
    """Whether the devices still have the names from before the rename."""
    labels = set()
    for name in root.glob("video*/name"):
        with contextlib.suppress(OSError):
            labels.add(name.read_text().strip())
    return not labels.isdisjoint(OLD_NAMES.values())


def own_camera(root: Path = CLASS) -> str | None:
    """This PC's first real camera."""
    for name in sorted(root.glob("video*/name"), key=lambda p: int(p.parent.name[5:])):
        with contextlib.suppress(OSError):
            if name.read_text().strip() not in {*NAMES.values(), *OLD_NAMES.values()}:
                return f"/dev/{name.parent.name}"
    return None


def problem() -> str | None:
    """Why there is no camera, in words for the tablet."""
    return None if devices() else MISSING


def encode_control(message: dict[str, object]) -> bytes:
    data = json.dumps(message).encode()
    return HEADER.pack(len(data) | CONTROL) + data


# Otherwise videorate makes up for all the time without pictures, before the first and in a pause.
END = (
    "videoconvert ! videoscale add-borders=true "
    f"! videorate skip-to-first=true max-duplication-time=500000000 ! {RAW} "
    "! appsink name=end sync=false max-buffers=2 drop=true"
)
TABLET = (
    "appsrc name=src is-live=true format=time do-timestamp=true "
    "caps=video/x-h264,stream-format=byte-stream,alignment=au "
    "! h264parse ! avdec_h264 max-threads=2 ! queue max-size-buffers=2 leaky=downstream "
    f"! videoconvert ! videoflip name=flip ! {END}"
)


def own_pipeline(device: str) -> str:
    return f"v4l2src device={device} ! decodebin ! {END}"


def output_pipeline(device: str) -> str:
    return (
        f"appsrc name=in is-live=true format=time do-timestamp=true caps={RAW} "
        f"max-buffers=2 leaky-type=downstream ! v4l2sink device={device} sync=false"
    )


def shown(kind: str, auto: str) -> str:
    """Which source a device shows now."""
    return "tablet" if kind == "tablet" else auto


def node_order(kind: str, device: str) -> str:
    """For ``pw-cli``: offers the device in PipeWire, where GNOME's Camera app looks. PipeWire does
    not do it alone: it looks once, at login, when nothing writes to the device yet and so it is
    no camera. It opens the device only while an app reads."""
    return (
        "create-node spa-node-factory { factory.name=api.v4l2.source device.api=v4l2 "
        f"api.v4l2.path={device} node.name=padbridge_camera_{kind} "
        f'node.description="{NAMES[kind]}" '
        "media.class=Video/Source media.role=Camera }\n"
    )


def pipewire_objects() -> list[dict]:
    try:
        dump = subprocess.run(["pw-dump"], capture_output=True, timeout=2, check=True).stdout
        return json.loads(dump)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def pipewire_nodes(objects: list[dict], device: str) -> set[int]:
    """The camera nodes of a device."""
    return {
        o["id"]
        for o in objects
        if (p := (o.get("info") or {}).get("props") or {}).get("media.class") == "Video/Source"
        and p.get("api.v4l2.path") == device
    }


def pipewire_users(objects: list[dict], device: str) -> list[int]:
    """The programs that read the device through PipeWire, which alone has it open then."""
    props = {o["id"]: (o.get("info") or {}).get("props") or {} for o in objects}
    nodes = pipewire_nodes(objects, device)
    readers = [
        p.get("link.input.node") for p in props.values() if p.get("link.output.node") in nodes
    ]
    clients = [props.get(props.get(node, {}).get("client.id"), {}) for node in readers]
    return [int(pid) for c in clients if (pid := c.get("application.process.id"))]


def watch_usage(device: str, report) -> None:  # pragma: no cover - needs the kernel module
    """Calls ``report(count)`` now and whenever a program starts or stops reading."""
    import fcntl

    fd = os.open(device, os.O_RDWR | os.O_NONBLOCK)
    fcntl.ioctl(fd, SUBSCRIBE, struct.pack("=3I20x", USAGE, 0, SEND_INITIAL))
    poll = select.poll()
    poll.register(fd, select.POLLPRI)
    while True:
        poll.poll()
        event = bytearray(136)
        try:
            fcntl.ioctl(fd, DEQUEUE, event)
        except OSError:
            time.sleep(0.2)
            continue
        kind, count = EVENT.unpack_from(event)
        if kind == USAGE:
            report(count)


def run() -> int:  # pragma: no cover - needs the kernel module
    import gi

    gi.require_version("Gst", "1.0")
    from gi.repository import GLib, Gst

    def emit(line: str) -> None:
        print(line, flush=True)

    found = devices()
    if not found:
        emit(f"error {MISSING}")
        return 1
    Gst.init(None)
    loop, code = GLib.MainLoop(), [0]

    def fail(_bus, message) -> None:
        emit(f"error {message.parse_error()[0].message}")
        code[0] = 1
        loop.quit()

    def build(text: str, on_error=fail):
        pipeline = Gst.parse_launch(text)
        bus = pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::error", on_error)
        return pipeline

    outputs = {kind: build(output_pipeline(device)) for kind, device in found.items()}
    inputs = {kind: pipeline.get_by_name("in") for kind, pipeline in outputs.items()}
    black = Gst.Buffer.new_wrapped(bytes((16, 128)) * (WIDTH * HEIGHT))
    own: list = [None]
    wanted = ["none"]
    used = dict.fromkeys(found, 0)
    last = dict.fromkeys(found, 0.0)

    def push(kind: str, picture) -> None:
        last[kind] = time.monotonic()
        picture.pts = picture.dts = picture.duration = Gst.CLOCK_TIME_NONE  # of another clock
        inputs[kind].emit("push-buffer", picture)

    def source_of(name: str, text: str, on_error=fail):
        """A pipeline whose pictures go to the devices that show it."""
        pipeline = build(text, on_error)
        end = pipeline.get_by_name("end")
        seen = [False]

        def sample(sink):
            picture = sink.emit("pull-sample").get_buffer()
            if name == "tablet" and not seen[0]:
                seen[0] = True
                emit("showing")
            for kind in inputs:
                if used[kind] and shown(kind, wanted[0]) == name:
                    push(kind, picture.copy())
            return Gst.FlowReturn.OK

        end.set_property("emit-signals", True)
        end.connect("new-sample", sample)
        return pipeline

    def fill() -> bool:
        """Black without a source. An unused device gets one picture a second, to stay listed."""
        now = time.monotonic()
        for kind in inputs:
            if now - last[kind] > 0.9:
                push(kind, black.copy())
        return True

    tablet = source_of("tablet", TABLET)
    source = tablet.get_by_name("src")
    for pipeline in (*outputs.values(), tablet):
        pipeline.set_state(Gst.State.PLAYING)
    fill()
    GLib.timeout_add(250, fill)

    offers: dict[str, subprocess.Popen | None] = {}

    def offer() -> bool:
        """A node lives as long as its pw-cli, which ends with this process or with PipeWire."""
        for kind, device in found.items():
            if kind in offers and ((old := offers[kind]) is None or old.poll() is None):
                continue
            offers[kind] = None
            if pipewire_nodes(pipewire_objects(), device):
                continue  # PipeWire found it alone
            try:
                offers[kind] = pw = subprocess.Popen(
                    ["setpriv", "--pdeathsig", "TERM", "pw-cli"], stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )  # fmt: skip
                pw.stdin.write(node_order(kind, device).encode())
                pw.stdin.flush()
            except OSError as e:  # the devices work without it
                emit(f"busy no camera in PipeWire: {e}")
        return True

    GLib.timeout_add(1500, lambda: bool(offer()) and False)  # a camera after its first picture
    GLib.timeout_add_seconds(10, offer)

    def own_failed(_bus, message) -> None:  # most often: another app uses it
        emit(f"busy {message.parse_error()[0].message}")
        stop_own()

    def stop_own() -> None:
        if own[0] is not None:
            own[0].set_state(Gst.State.NULL)
            own[0] = None

    def settle() -> bool:
        """The PC's own camera is only open while it is shown to someone."""
        device = own_camera()
        if wanted[0] == "pc" and used.get("auto") and device:
            if own[0] is None:
                own[0] = source_of("pc", own_pipeline(device), own_failed)
                own[0].set_state(Gst.State.PLAYING)
        else:
            stop_own()
        return False

    def usage(kind: str, count: int) -> bool:
        if (count > 0) != (used[kind] > 0):
            emit(f"use {kind} {int(count > 0)}")
        used[kind] = count
        return settle()

    def control(message: dict) -> bool:
        if "rotate" in message:
            tablet.get_by_name("flip").set_property("method", FLIPS[message["rotate"]])
        if "auto" in message:
            wanted[0] = message["auto"]
            settle()
        return False

    def feed() -> None:
        from padbridge.mirror.viewer import _read_exact

        stdin = os.fdopen(sys.stdin.fileno(), "rb", buffering=0, closefd=False)
        while len(head := _read_exact(stdin, 4)) == 4:
            size = HEADER.unpack(head)[0]
            data = _read_exact(stdin, size & ~CONTROL)
            if size & CONTROL:
                GLib.idle_add(control, json.loads(data))
            else:
                source.emit("push-buffer", Gst.Buffer.new_wrapped(data))
        GLib.idle_add(loop.quit)

    def watch(kind: str, device: str) -> None:
        time.sleep(1)  # the first picture makes the device a camera
        watch_usage(device, lambda count: GLib.idle_add(usage, kind, count))

    for kind, device in found.items():
        threading.Thread(target=watch, args=(kind, device), daemon=True).start()
    threading.Thread(target=feed, daemon=True).start()
    emit("ready")
    loop.run()
    stop_own()
    for pw in filter(None, offers.values()):
        pw.terminate()
    for pipeline in (*outputs.values(), tablet):
        pipeline.set_state(Gst.State.NULL)
    return code[0]
