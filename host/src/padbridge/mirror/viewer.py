"""``padbridge viewer``: shows the tablet's H.264 screen fullscreen on one PC display.

It runs as its own process, started by the host (like pw-record for audio), so a GTK or
GStreamer stall or crash can never freeze the host. The pipe protocol is deliberately small:

- stdin: access units, each a 4-byte big-endian length followed by Annex-B bytes. Whole
  units (alignment=au) let the decoder start on a frame at once instead of waiting for the
  next start code.
- stdout: one event per line: ``ready``, ``showing <w>x<h>``, ``error <detail>``, and with
  ``--input`` also ``input <json>`` for the PC's mouse and keyboard over the picture
  (coordinates are fractions of the picture, 0-1).

The window goes fullscreen with ``Gtk.Window.fullscreen_on_monitor``, the supported way to
pick a monitor on GNOME Wayland, and letterboxes the picture on black without a cursor.
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import threading
import time
from collections.abc import Callable, Iterator
from typing import BinaryIO

UNIT_HEADER = struct.Struct("!I")
MAX_UNIT = 8 * 1024 * 1024
TITLE = "Pad Go mirror"
EXIT_DISPLAY_GONE = 3
MAX_PLACEMENT_RETRIES = 5


def encode_unit(data: bytes) -> bytes:
    """Frame one access unit for the viewer's stdin."""
    return UNIT_HEADER.pack(len(data)) + data


def _read_exact(stream: BinaryIO, size: int) -> bytes:
    parts, got = [], 0
    while got < size:
        part = stream.read(size - got)
        if not part:
            break
        parts.append(part)
        got += len(part)
    return b"".join(parts)


def read_units(stream: BinaryIO) -> Iterator[bytes]:
    """Yield access units from a stream written with encode_unit, until EOF."""
    while True:
        head = _read_exact(stream, UNIT_HEADER.size)
        if len(head) < UNIT_HEADER.size:
            return
        (size,) = UNIT_HEADER.unpack(head)
        if size == 0 or size > MAX_UNIT:
            raise ValueError(f"bad unit size {size}")
        data = _read_exact(stream, size)
        if len(data) < size:
            return
        yield data


def pipeline_description(decoder: str, sink: str) -> str:
    """appsrc -> parse -> decode -> sink. ``sync=false``: show each frame as it arrives."""
    caps = "video/x-h264,stream-format=byte-stream,alignment=au"
    return (
        f"appsrc name=src is-live=true do-timestamp=true format=time caps={caps} "
        f"! h264parse ! {decoder} ! videoconvert ! {sink} name=sink sync=false"
    )


def choose_elements(prefer: str, have: Callable[[str], bool]) -> tuple[str, str]:
    """Pick the decoder (VA-API unless told otherwise) and the sink that exist."""
    decoder = "vah264dec" if prefer != "cpu" and have("vah264dec") else "avdec_h264"
    sink = "gtk4paintablesink" if have("gtk4paintablesink") else "appsink"
    return decoder, sink


def emit(line: str) -> None:
    print(line, flush=True)


def to_picture(
    x: float, y: float, widget: tuple[int, int], video: tuple[int, int]
) -> tuple[float, float]:
    """Window point to a fraction of the letterboxed picture, clamped to it."""
    (ww, wh), (vw, vh) = widget, video
    if ww <= 0 or wh <= 0 or vw <= 0 or vh <= 0:
        return 0.0, 0.0
    scale = min(ww / vw, wh / vh)
    left, top = (ww - vw * scale) / 2, (wh - vh * scale) / 2
    fx = (x - left) / (vw * scale)
    fy = (y - top) / (vh * scale)
    return min(max(fx, 0.0), 1.0), min(max(fy, 0.0), 1.0)


def emit_input(event: dict[str, object]) -> None:
    emit("input " + json.dumps(event, separators=(",", ":")))


def run(
    monitor_id: str, prefer: str = "auto", interactive: bool = False
) -> int:  # pragma: no cover
    import gi

    gi.require_version("Gst", "1.0")
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, GLib, Gst, Gtk

    Gst.init(None)
    if not Gtk.init_check():
        emit("error no graphical session")
        return 1

    display = Gdk.Display.get_default()
    monitors = display.get_monitors()

    def find_monitor():
        for i in range(monitors.get_n_items()):
            m = monitors.get_item(i)
            if m.get_connector() == monitor_id:
                return m
        return None

    target = find_monitor()
    if target is None:
        emit(f"error display {monitor_id} not found")
        return EXIT_DISPLAY_GONE

    decoder, sink_name = choose_elements(prefer, lambda n: Gst.ElementFactory.find(n) is not None)
    pipeline = Gst.parse_launch(pipeline_description(decoder, sink_name))
    src = pipeline.get_by_name("src")
    sink = pipeline.get_by_name("sink")
    loop = GLib.MainLoop()
    result = {"code": 0}

    def quit_with(code: int, line: str | None = None) -> bool:
        if line:
            emit(line)
        result["code"] = code
        loop.quit()
        return False

    css = Gtk.CssProvider()
    css.load_from_string(
        "window.padbridge-mirror { background: black; }"
        ".padbridge-nav { background: rgba(32, 33, 36, 0.88); border-radius: 28px; padding: 8px; }"
        ".padbridge-nav button { border-radius: 20px; padding: 6px 14px; color: white; }"
    )
    Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    window = Gtk.Window(title=TITLE)
    window.add_css_class("padbridge-mirror")
    # A mirror hides the cursor; the second screen needs it, since Android draws no pointer.
    window.set_cursor_from_name("default" if interactive else "none")
    picture = Gtk.Picture()
    picture.set_content_fit(Gtk.ContentFit.CONTAIN)  # letterbox, never stretch
    window.set_child(picture)
    window.connect("close-request", lambda *_: quit_with(0) or True)

    if sink_name == "gtk4paintablesink":
        picture.set_paintable(sink.get_property("paintable"))
    else:
        # Fallback without gstreamer1.0-gtk4: copy each frame into a texture.
        sink.set_property("caps", Gst.Caps.from_string("video/x-raw,format=BGRx"))
        sink.set_property("emit-signals", True)
        sink.set_property("max-buffers", 1)
        sink.set_property("drop", True)

        def show(texture) -> bool:
            picture.set_paintable(texture)
            return False

        def on_sample(appsink) -> Gst.FlowReturn:
            sample = appsink.emit("pull-sample")
            s = sample.get_caps().get_structure(0)
            w, h = s.get_value("width"), s.get_value("height")
            buf = sample.get_buffer()
            ok, info = buf.map(Gst.MapFlags.READ)
            if ok:
                data = GLib.Bytes.new(info.data)
                buf.unmap(info)
                texture = Gdk.MemoryTexture.new(w, h, Gdk.MemoryFormat.B8G8R8X8, data, w * 4)
                GLib.idle_add(show, texture)
            return Gst.FlowReturn.OK

        sink.connect("new-sample", on_sample)

    if interactive:
        _add_input(Gtk, Gdk, window, picture)
        _add_nav_bar(Gtk, GLib, window, picture)

    shown = threading.Event()

    def on_first_buffer(pad, _info):
        if not shown.is_set():
            shown.set()
            caps = pad.get_current_caps()
            s = caps.get_structure(0) if caps else None
            size = f"{s.get_value('width')}x{s.get_value('height')}" if s else "?"
            GLib.idle_add(emit, f"showing {size}")
        return Gst.PadProbeReturn.REMOVE

    sink.get_static_pad("sink").add_probe(Gst.PadProbeType.BUFFER, on_first_buffer)

    def on_bus(_bus, message) -> None:
        if message.type == Gst.MessageType.ERROR:
            err, _debug = message.parse_error()
            quit_with(1, f"error {err.message}")

    bus = pipeline.get_bus()
    bus.add_signal_watch()
    bus.connect("message", on_bus)

    # GNOME may put the window elsewhere: when a monitor layout changes (PadBridge removes the
    # tablet's virtual monitor right after a mirror starts), fullscreen windows can be moved
    # to the primary monitor. Watch where it really is and ask for the right monitor again.
    placement = {"retries": 0, "pending": False}

    def place() -> bool:
        placement["pending"] = False
        monitor = find_monitor()
        if monitor is not None:
            window.fullscreen_on_monitor(monitor)
        return False

    def place_soon(delay_ms: int = 300) -> None:
        if not placement["pending"] and placement["retries"] < MAX_PLACEMENT_RETRIES:
            placement["pending"] = True
            placement["retries"] += 1
            GLib.timeout_add(delay_ms, place)

    def on_enter_monitor(_surface, monitor) -> None:
        connector = monitor.get_connector() or "?"
        emit(f"monitor {connector}")
        if connector != monitor_id:
            place_soon()

    def on_monitors_changed(*_args) -> None:
        if find_monitor() is None:
            quit_with(EXIT_DISPLAY_GONE, f"error display {monitor_id} disconnected")
            return
        placement["retries"] = 0  # a new layout: allow fresh corrections
        place_soon(500)

    monitors.connect("items-changed", on_monitors_changed)

    def feed() -> None:
        try:
            # Unbuffered: a daemon thread blocked in a BufferedReader aborts interpreter shutdown.
            stdin = os.fdopen(sys.stdin.fileno(), "rb", buffering=0, closefd=False)
            for unit in read_units(stdin):
                src.emit("push-buffer", Gst.Buffer.new_wrapped(unit))
        except (ValueError, OSError) as exc:
            GLib.idle_add(quit_with, 1, f"error input: {exc}")
            return
        GLib.idle_add(quit_with, 0)  # host closed the pipe: mirror ended

    window.fullscreen_on_monitor(target)
    window.present()
    surface = window.get_surface()
    if surface is not None:
        surface.connect("enter-monitor", on_enter_monitor)
    pipeline.set_state(Gst.State.PLAYING)
    threading.Thread(target=feed, name="mirror-feed", daemon=True).start()
    emit("ready")
    try:
        loop.run()
    finally:
        pipeline.set_state(Gst.State.NULL)
        window.destroy()
    return result["code"]


NAV_SHORTCUTS = {"Left": "back", "Right": "forward", "Home": "home", "r": "recents", "R": "recents"}
NAV_BUTTONS = (
    ("back", "go-previous-symbolic", "Back"),
    ("home", "go-home-symbolic", "Home"),
    ("recents", "view-app-grid-symbolic", "Recent apps"),
    ("forward", "go-next-symbolic", "Forward"),
)
BAR_ZONE_PX = 110  # the bar shows when the pointer is this close to the bottom


def _add_nav_bar(Gtk, GLib, window, picture) -> None:  # pragma: no cover - needs a display
    """Back / Home / Recent apps / Forward, sliding up at the bottom of the second screen
    (Android shows no navigation bar there)."""
    overlay = Gtk.Overlay()
    window.set_child(overlay)
    overlay.set_child(picture)
    bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    bar.add_css_class("padbridge-nav")
    for action, icon, label in NAV_BUTTONS:
        button = Gtk.Button()
        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        content.append(Gtk.Image.new_from_icon_name(icon))
        content.append(Gtk.Label(label=label))
        button.set_child(content)
        button.connect("clicked", lambda _b, a=action: emit_input({"t": "nav", "a": a}))
        bar.append(button)
    revealer = Gtk.Revealer()
    revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
    revealer.set_child(bar)
    revealer.set_halign(Gtk.Align.CENTER)
    revealer.set_valign(Gtk.Align.END)
    revealer.set_margin_bottom(18)
    overlay.add_overlay(revealer)
    hide = {"id": 0}

    def hide_later() -> None:
        if hide["id"]:
            GLib.source_remove(hide["id"])

        def done() -> bool:
            hide["id"] = 0
            revealer.set_reveal_child(False)
            return False

        hide["id"] = GLib.timeout_add(1500, done)

    def on_motion(_c, _x, y) -> None:
        if y >= overlay.get_height() - BAR_ZONE_PX:
            if hide["id"]:
                GLib.source_remove(hide["id"])
                hide["id"] = 0
            revealer.set_reveal_child(True)
        elif revealer.get_reveal_child() and not hide["id"]:
            hide_later()

    motion = Gtk.EventControllerMotion()
    motion.connect("motion", on_motion)
    overlay.add_controller(motion)


def _add_input(Gtk, Gdk, window, picture) -> None:  # pragma: no cover - needs a display
    """Mouse and keyboard over the picture become ``input`` events for the second screen."""
    last_move = [0.0]

    def where(x: float, y: float) -> tuple[float, float]:
        paintable = picture.get_paintable()
        video = (
            (paintable.get_intrinsic_width(), paintable.get_intrinsic_height())
            if paintable
            else (0, 0)
        )
        fx, fy = to_picture(x, y, (picture.get_width(), picture.get_height()), video)
        return round(fx, 5), round(fy, 5)

    motion = Gtk.EventControllerMotion()

    def on_motion(_c, x, y):
        now = time.monotonic()
        if now - last_move[0] >= 0.008:  # about 120 events a second is plenty
            last_move[0] = now
            fx, fy = where(x, y)
            emit_input({"t": "move", "x": fx, "y": fy})

    motion.connect("motion", on_motion)
    picture.add_controller(motion)

    click = Gtk.GestureClick()
    click.set_button(0)  # every button

    def on_button(gesture, down, x, y):
        fx, fy = where(x, y)
        emit_input(
            {"t": "button", "b": gesture.get_current_button(), "down": down, "x": fx, "y": fy}
        )

    click.connect("pressed", lambda g, _n, x, y: on_button(g, True, x, y))
    click.connect("released", lambda g, _n, x, y: on_button(g, False, x, y))
    picture.add_controller(click)

    scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.BOTH_AXES)

    def on_scroll(_c, dx, dy):
        emit_input({"t": "scroll", "dx": round(dx, 3), "dy": round(dy, 3)})
        return True

    scroll.connect("scroll", on_scroll)
    picture.add_controller(scroll)

    keys = Gtk.EventControllerKey()

    def on_key(down: bool, keyval: int, state) -> bool:
        mods = Gdk.ModifierType
        name = Gdk.keyval_name(keyval) or ""
        if state & mods.ALT_MASK and name in NAV_SHORTCUTS:
            if down:
                emit_input({"t": "nav", "a": NAV_SHORTCUTS[name]})
            return True
        unicode = Gdk.keyval_to_unicode(keyval)
        emit_input({
            "t": "key", "down": down, "name": Gdk.keyval_name(keyval) or "",
            "text": chr(unicode) if unicode >= 32 and unicode != 127 else "",
            "ctrl": bool(state & mods.CONTROL_MASK), "alt": bool(state & mods.ALT_MASK),
            "shift": bool(state & mods.SHIFT_MASK), "super": bool(state & mods.SUPER_MASK),
        })  # fmt: skip
        return True  # everything goes to Android, nothing to this window

    keys.connect("key-pressed", lambda _c, kv, _code, st: on_key(True, kv, st))
    keys.connect("key-released", lambda _c, kv, _code, st: on_key(False, kv, st))
    window.add_controller(keys)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - thin CLI
    parser = argparse.ArgumentParser(prog="padbridge viewer", description=__doc__.split("\n")[0])
    parser.add_argument("--monitor", required=True, help="connector, e.g. HDMI-1")
    parser.add_argument("--decoder", choices=("auto", "cpu"), default="auto")
    parser.add_argument("--input", action="store_true", help="forward mouse and keyboard")
    args = parser.parse_args(argv)
    return run(args.monitor, args.decoder, args.input)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
