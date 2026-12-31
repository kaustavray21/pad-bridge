"""GStreamer capture -> H.264 pipeline producing access units (PROTOCOL.md §7).

Sources:
- ``virtual``: the Mutter virtual monitor's PipeWire node. Caps use max-framerate
  (a fixed framerate fails on GNOME 49). Mutter only sends frames when the
  monitor's content changes: 2-3 at start-up, then nothing on an idle desktop.
  Measured on GNOME 49, those start-up frames were often lost before the encoder
  produced output (0-2 of them encoded, whatever the queue/convert layout), and
  pipewiresrc keepalive-time did not repeat frames. So the virtual source runs as
  two pipelines bridged in Python (``BridgedCapturePipeline``) that re-push the
  last raw frame while the screen is idle.
- ``test``: a live videotestsrc pattern, for working without a desktop session.

Encoders are configured for low latency: no B-frames, one slice, one reference
frame, and a keyframe every 2 x fps frames (two seconds in motion, up to 30 s idle).
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from padbridge.display.consumer import ConsumerError, caps_for

log = logging.getLogger("padbridge.capture")

STATS_WINDOW_S = 2.0


VA_WIDTH_ALIGN = 128


def encoder_chain(encoder: str, bitrate_kbps: int, fps: int, width: int = 1280) -> str:
    gop = max(1, fps * 2)
    if encoder == "vah264enc":
        # Measured (Intel iHD, GNOME 49): vapostproc garbles frames (sheared rows, wrong
        # colours) when the width is not a multiple of 128, e.g. 1680. Convert on the CPU then.
        convert = (
            "vapostproc ! video/x-raw(memory:VAMemory),format=NV12"
            if width % VA_WIDTH_ALIGN == 0
            else "videoconvert ! video/x-raw,format=NV12"
        )
        return (
            f"{convert} "
            f"! vah264enc name=enc rate-control=cbr bitrate={bitrate_kbps} key-int-max={gop} "
            "b-frames=0 ref-frames=1 num-slices=1 target-usage=7"
        )
    if encoder == "x264enc":
        return (
            "videoconvert ! video/x-raw,format=I420 "
            f"! x264enc name=enc tune=zerolatency speed-preset=ultrafast bitrate={bitrate_kbps} "
            f"key-int-max={gop} bframes=0"
        )
    if encoder == "openh264enc":
        return (
            "videoconvert ! video/x-raw,format=I420 "
            f"! openh264enc name=enc bitrate={bitrate_kbps * 1000} gop-size={gop} usage-type=screen"
        )
    raise ValueError(f"unsupported encoder {encoder!r}")


def source_chain(source: str, width: int, height: int, fps: int, node_id: int | None) -> str:
    if source == "virtual":
        if node_id is None:
            raise ValueError("virtual source needs a PipeWire node id")
        return f"pipewiresrc path={node_id} do-timestamp=true ! {caps_for(width, height, fps)}"
    if source == "test":
        return (
            "videotestsrc is-live=true pattern=smpte "
            f"! video/x-raw,width={width},height={height},framerate={fps}/1 "
            '! timeoverlay halignment=center valignment=center font-desc="Sans 48"'
        )
    raise ValueError(f"unsupported source {source!r}")


ENCODE_TAIL = (
    "! h264parse config-interval=-1 "
    "! video/x-h264,stream-format=byte-stream,alignment=au "
    "! appsink name=sink sync=false emit-signals=true max-buffers=4 drop=true"
)
LEAKY_QUEUE = "queue leaky=downstream max-size-buffers=1 max-size-bytes=0 max-size-time=0"
IDLE_REPEAT_S = 0.5


def virtual_descriptions(
    node_id: int, encoder: str, width: int, height: int, fps: int, bitrate_kbps: int
) -> tuple[str, str]:
    """(raw capture pipeline, encode pipeline) for BridgedCapturePipeline."""
    raw_sink = "appsink name=raw sync=false emit-signals=true max-buffers=1 drop=true"
    dump = os.environ.get("PADBRIDGE_DEBUG_DUMP")
    if dump:
        # Diagnostics: thumbnails of every raw frame from the same pipewiresrc, before encoding.
        raw_sink = (
            f"tee name=dbg ! queue ! {raw_sink} dbg. ! queue ! videoconvert ! videoscale "
            "! video/x-raw,format=GRAY8,width=224,height=160 "
            f"! multifilesink location={dump}/r%05d.gray"
        )
    raw = f"{source_chain('virtual', width, height, fps, node_id)} ! {raw_sink}"
    encode = (
        "appsrc name=src is-live=true format=time do-timestamp=true "
        f"! {LEAKY_QUEUE} ! {encoder_chain(encoder, bitrate_kbps, fps, width)} {ENCODE_TAIL}"
    )
    return raw, encode


def pipeline_description(
    source: str, encoder: str, width: int, height: int, fps: int, bitrate_kbps: int,
    node_id: int | None = None,
) -> str:  # fmt: skip
    return (
        f"{source_chain(source, width, height, fps, node_id)} "
        f"! {LEAKY_QUEUE} ! {encoder_chain(encoder, bitrate_kbps, fps, width)} {ENCODE_TAIL}"
    )


@dataclass(frozen=True)
class EncodedUnit:
    data: bytes
    pts_us: int
    keyframe: bool


@dataclass
class CaptureStats:
    frames: int = 0
    keyframes: int = 0
    bytes: int = 0
    last_frame_at: float | None = None
    fps: float = 0.0
    kbps: float = 0.0


class CapturePipeline:
    """Runs one pipeline; ``on_unit`` is called from GStreamer's streaming thread."""

    def __init__(
        self,
        description: str,
        on_unit: Callable[[EncodedUnit], None] = lambda unit: None,
        *,
        gst: Any = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.description = description
        self._on_unit = on_unit
        self._gst = gst
        self._clock = clock
        self._pipeline: Any = None
        self._lock = threading.Lock()
        self._window: deque[tuple[float, int]] = deque()
        self._bitrate_kbps: int | None = None  # None: as in the description
        self.stats = CaptureStats()

    def _gst_module(self) -> Any:
        if self._gst is None:
            from padbridge.display.consumer import _gst

            self._gst = _gst()
        return self._gst

    def start(self) -> None:
        try:
            self._start_encode()
        except ConsumerError:
            self.close()
            raise

    def _start_encode(self) -> None:
        Gst = self._gst_module()
        try:
            self._pipeline = Gst.parse_launch(self.description)
        except Exception as exc:
            raise ConsumerError(f"cannot build capture pipeline: {exc}") from exc
        self._pipeline.get_by_name("sink").connect("new-sample", self._on_sample)
        if self._bitrate_kbps is not None:
            self.set_bitrate(self._bitrate_kbps)
        if self._pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            error = self._bus_error(self._pipeline)
            self._stop_encode()
            raise ConsumerError(error or "capture pipeline failed to start")

    def _stop_encode(self) -> None:
        pipeline, self._pipeline = self._pipeline, None
        if pipeline is not None:
            pipeline.set_state(self._gst_module().State.NULL)

    def _on_sample(self, sink: Any) -> Any:
        Gst = self._gst
        sample = sink.emit("pull-sample")
        if sample is None:
            return Gst.FlowReturn.OK
        buf = sample.get_buffer()
        data = buf.extract_dup(0, buf.get_size())
        keyframe = not buf.has_flags(Gst.BufferFlags.DELTA_UNIT)
        pts = buf.pts if buf.pts != Gst.CLOCK_TIME_NONE else 0
        self.record(len(data), keyframe)
        self._on_unit(EncodedUnit(data, pts // 1000, keyframe))
        return Gst.FlowReturn.OK

    def record(self, size: int, keyframe: bool) -> None:
        now = self._clock()
        with self._lock:
            s = self.stats
            s.frames += 1
            s.keyframes += int(keyframe)
            s.bytes += size
            s.last_frame_at = now
            self._window.append((now, size))
            self._refresh(now)

    def _refresh(self, now: float) -> None:
        while self._window and now - self._window[0][0] > STATS_WINDOW_S:
            self._window.popleft()
        total = sum(size for _, size in self._window)
        self.stats.fps = len(self._window) / STATS_WINDOW_S
        self.stats.kbps = total * 8 / 1000 / STATS_WINDOW_S

    def snapshot(self) -> CaptureStats:
        with self._lock:
            self._refresh(self._clock())
            s = self.stats
            return CaptureStats(s.frames, s.keyframes, s.bytes, s.last_frame_at, s.fps, s.kbps)

    def force_keyframe(self) -> None:
        """Ask the encoder for an immediate keyframe (thread-safe upstream event)."""
        pipeline = self._pipeline
        if pipeline is None:
            return
        import gi

        gi.require_version("GstVideo", "1.0")
        from gi.repository import GstVideo

        Gst = self._gst_module()
        event = GstVideo.video_event_new_upstream_force_key_unit(Gst.CLOCK_TIME_NONE, True, 0)
        pipeline.get_by_name("sink").send_event(event)

    def set_bitrate(self, kbps: int) -> None:
        """Change the running encoder's bitrate; a restarted encoder keeps it."""
        self._bitrate_kbps = kbps
        pipeline = self._pipeline
        if pipeline is None:
            return
        encoder = pipeline.get_by_name("enc")
        in_bits = encoder.get_factory().get_name() == "openh264enc"
        encoder.set_property("bitrate", kbps * 1000 if in_bits else kbps)

    def poll_error(self) -> str | None:
        return self._bus_error(self._pipeline)

    def _bus_error(self, pipeline: Any, part: str = "capture") -> str | None:
        if pipeline is None:
            return None
        Gst = self._gst_module()
        msg = pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS)
        if msg is None:
            return None
        if msg.type == Gst.MessageType.EOS:
            return f"{part} stream ended"
        err, _debug = msg.parse_error()
        return f"{part} pipeline error: {err.message}"

    def close(self) -> None:
        self._stop_encode()


class BridgedCapturePipeline(CapturePipeline):
    """Raw capture pipeline -> Python -> encode pipeline, repeating the last frame when idle.

    Each raw frame is deep-copied and the PipeWire buffer released at once. Pushing
    shallow copies (sharing PipeWire memory) let Mutter reuse that memory while the
    encoder still read it: on the tablet, stale frames (an empty desktop) flashed
    between current ones (2026-11-22). Empty or corrupt buffers are skipped for the
    same reason. The owned copy is re-pushed while the screen is idle.

    Either pipeline can be restarted alone (P2.5). Mutter keeps the virtual monitor while
    its consumer is away, so neither restart moves the user's windows.
    """

    self_healing = True

    def __init__(
        self,
        raw_description: str,
        encode_description: str,
        on_unit: Callable[[EncodedUnit], None] = lambda unit: None,
        *,
        repeat_after: float = IDLE_REPEAT_S,
        gst: Any = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(encode_description, on_unit, gst=gst, clock=clock)
        self.raw_description = raw_description
        self.repeat_after = repeat_after
        self._raw: Any = None
        self._src: Any = None
        self._last: Any = None
        self._last_push = 0.0
        self._caps_set = False
        self._caps: Any = None
        self._push_lock = threading.Lock()
        self._stop = threading.Event()
        self._repeater: threading.Thread | None = None
        self.source_frames = 0
        self.skipped = 0
        self.repeats = 0

    def start(self) -> None:
        super().start()  # encode pipeline: appsrc -> encoder -> appsink
        self._src = self._pipeline.get_by_name("src")
        try:
            self._start_raw()
        except ConsumerError:
            self.close()
            raise
        self._stop.clear()
        self._repeater = threading.Thread(
            target=self._repeat_loop, name="capture-repeat", daemon=True
        )
        self._repeater.start()

    def _on_raw(self, sink: Any) -> Any:
        Gst = self._gst
        sample = sink.emit("pull-sample")
        if sample is None:
            return Gst.FlowReturn.OK
        buffer = sample.get_buffer()
        bad = Gst.BufferFlags.CORRUPTED | Gst.BufferFlags.GAP
        if buffer.get_size() == 0 or buffer.get_flags() & bad:
            self.skipped += 1
            return Gst.FlowReturn.OK
        owned = buffer.copy_deep()  # our own pixels; the PipeWire buffer goes back now
        with self._push_lock:
            self._caps = sample.get_caps()
            if self._src is not None and not self._caps_set:
                self._src.set_property("caps", self._caps)
                self._caps_set = True
            self._last = owned
            self.source_frames += 1
            self._push(owned)
        return Gst.FlowReturn.OK

    def _push(self, buffer: Any) -> None:
        """Caller holds _push_lock. appsrc's do-timestamp stamps the shallow copy."""
        if self._src is None:
            return  # the encoder is down; the frame is kept for when it returns
        Gst = self._gst
        copy = buffer.copy()
        copy.pts = copy.dts = Gst.CLOCK_TIME_NONE
        copy.duration = Gst.CLOCK_TIME_NONE
        self._src.emit("push-buffer", copy)
        self._last_push = self._clock()

    def _repeat_loop(self) -> None:
        while not self._stop.wait(0.1):
            with self._push_lock:
                if self._last is not None and self._clock() - self._last_push >= self.repeat_after:
                    self.repeats += 1
                    self._push(self._last)

    def _start_raw(self) -> None:
        Gst = self._gst_module()
        try:
            self._raw = Gst.parse_launch(self.raw_description)
        except Exception as exc:
            raise ConsumerError(f"cannot build capture pipeline: {exc}") from exc
        self._raw.get_by_name("raw").connect("new-sample", self._on_raw)
        if self._raw.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            error = self._bus_error(self._raw)
            self._stop_raw()
            raise ConsumerError(error or "PipeWire capture failed to start")

    def _stop_raw(self) -> None:
        raw, self._raw = self._raw, None
        if raw is not None:
            raw.set_state(self._gst_module().State.NULL)

    @property
    def has_frame(self) -> bool:
        return self._last is not None

    def encoder_error(self) -> str | None:
        if self._pipeline is None:
            return "encoder is not running"
        return self._bus_error(self._pipeline, "encoder")

    def capture_error(self) -> str | None:
        if self._raw is None:
            return "capture is not running"
        return self._bus_error(self._raw)

    def restart_encoder(self) -> None:
        with self._push_lock:
            self._src = None
            self._stop_encode()
            self._start_encode()
            self._src = self._pipeline.get_by_name("src")
            self._caps_set = self._caps is not None
            if self._caps_set:
                # An idle screen sends nothing new: restart from the frame we already have.
                self._src.set_property("caps", self._caps)
                if self._last is not None:
                    self._push(self._last)

    def restart_capture(self) -> None:
        self._stop_raw()  # not under _push_lock: the streaming thread being joined takes it
        self._start_raw()

    def poll_error(self) -> str | None:
        return super().poll_error() or self._bus_error(self._raw)

    def close(self) -> None:
        self._stop.set()
        if self._repeater is not None:
            self._repeater.join(timeout=1)
            self._repeater = None
        self._stop_raw()
        with self._push_lock:
            self._last = self._src = None
        super().close()


def make_pipeline(
    description: str | tuple[str, str], on_unit: Callable[[EncodedUnit], None]
) -> Any:
    """Factory used by VideoService: a (raw, encode) tuple means the bridged pipeline."""
    if isinstance(description, tuple):
        return BridgedCapturePipeline(*description, on_unit)
    return CapturePipeline(description, on_unit)
