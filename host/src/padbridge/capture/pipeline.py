"""GStreamer capture -> H.264 pipeline producing access units (PROTOCOL.md §7).

Sources:
- ``virtual``: the Mutter virtual monitor's PipeWire node. Caps use max-framerate
  (a fixed framerate fails on GNOME 49). Mutter only sends frames when the
  monitor's content changes, so an idle desktop yields almost none; measured on
  GNOME 49, pipewiresrc keepalive-time (with or without always-copy) did not
  change that. New clients get a picture from the cached GOP instead (P1.8).
- ``test``: a live videotestsrc pattern, for working without a desktop session.

Encoders are configured for low latency: no B-frames, one slice, one reference
frame, and a keyframe at least every two seconds.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from padbridge.display.consumer import ConsumerError, caps_for

log = logging.getLogger("padbridge.capture")

STATS_WINDOW_S = 2.0


def encoder_chain(encoder: str, bitrate_kbps: int, fps: int) -> str:
    gop = max(1, fps * 2)
    if encoder == "vah264enc":
        return (
            "vapostproc ! video/x-raw(memory:VAMemory),format=NV12 "
            f"! vah264enc rate-control=cbr bitrate={bitrate_kbps} key-int-max={gop} "
            "b-frames=0 ref-frames=1 num-slices=1 target-usage=7"
        )
    if encoder == "x264enc":
        return (
            "videoconvert ! video/x-raw,format=I420 "
            f"! x264enc tune=zerolatency speed-preset=ultrafast bitrate={bitrate_kbps} "
            f"key-int-max={gop} bframes=0"
        )
    if encoder == "openh264enc":
        return (
            "videoconvert ! video/x-raw,format=I420 "
            f"! openh264enc bitrate={bitrate_kbps * 1000} gop-size={gop} usage-type=screen"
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


def pipeline_description(
    source: str, encoder: str, width: int, height: int, fps: int, bitrate_kbps: int,
    node_id: int | None = None,
) -> str:  # fmt: skip
    return (
        f"{source_chain(source, width, height, fps, node_id)} "
        "! queue leaky=downstream max-size-buffers=1 max-size-bytes=0 max-size-time=0 "
        f"! {encoder_chain(encoder, bitrate_kbps, fps)} "
        "! h264parse config-interval=-1 "
        "! video/x-h264,stream-format=byte-stream,alignment=au "
        "! appsink name=sink sync=false emit-signals=true max-buffers=4 drop=true"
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
        self.stats = CaptureStats()

    def _gst_module(self) -> Any:
        if self._gst is None:
            from padbridge.display.consumer import _gst

            self._gst = _gst()
        return self._gst

    def start(self) -> None:
        Gst = self._gst_module()
        try:
            self._pipeline = Gst.parse_launch(self.description)
        except Exception as exc:
            raise ConsumerError(f"cannot build capture pipeline: {exc}") from exc
        self._pipeline.get_by_name("sink").connect("new-sample", self._on_sample)
        if self._pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            error = self.poll_error()
            self.close()
            raise ConsumerError(error or "capture pipeline failed to start")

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

    def poll_error(self) -> str | None:
        if self._pipeline is None:
            return None
        Gst = self._gst_module()
        msg = self._pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS)
        if msg is None:
            return None
        if msg.type == Gst.MessageType.EOS:
            return "capture stream ended"
        err, _debug = msg.parse_error()
        return f"capture pipeline error: {err.message}"

    def close(self) -> None:
        if self._pipeline is not None:
            self._pipeline.set_state(self._gst_module().State.NULL)
            self._pipeline = None
