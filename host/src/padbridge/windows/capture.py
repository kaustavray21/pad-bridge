"""Screen capture and H.264 on the graphics card, through GStreamer's Direct3D 11 elements."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from padbridge.capture.pipeline import (
    ENCODE_TAIL,
    LEAKY_QUEUE,
    CapturePipeline,
    EncodedUnit,
)
from padbridge.capture.pipeline import make_pipeline as shared_pipeline
from padbridge.display.consumer import ConsumerError
from padbridge.windows.screens import monitor_handle

FIRST_PICTURE_SECONDS = 3.0
GPU = "video/x-raw(memory:D3D11Memory)"
TO_CPU = "d3d11download ! videoconvert ! video/x-raw,format=I420 ! "


def encoder_element(encoder: str, kbps: int, fps: int) -> str:
    gop = max(1, fps * 2)
    chains = {
        "amfh264enc": f"amfh264enc name=enc usage=ultra-low-latency rate-control=cbr "
        f"bitrate={kbps} gop-size={gop}",
        "nvautogpuh264enc": f"nvautogpuh264enc name=enc rc-mode=cbr bframes=0 zerolatency=true "
        f"bitrate={kbps} gop-size={gop}",
        "qsvh264enc": f"qsvh264enc name=enc rate-control=cbr b-frames=0 low-latency=true "
        f"bitrate={kbps} gop-size={gop}",
        "mfh264enc": f"mfh264enc name=enc rc-mode=cbr bframes=0 low-latency=true "
        f"bitrate={kbps} gop-size={gop}",
        "x264enc": f"{TO_CPU}x264enc name=enc tune=zerolatency speed-preset=ultrafast "
        f"bframes=0 bitrate={kbps} key-int-max={gop}",
        "openh264enc": f"{TO_CPU}openh264enc name=enc usage-type=screen "
        f"bitrate={kbps * 1000} gop-size={gop}",
    }
    if encoder not in chains:
        raise ValueError(f"unsupported encoder {encoder!r}")
    return chains[encoder]


@dataclass(frozen=True)
class ScreenCapture:
    device: str
    encoder: str
    width: int
    height: int
    fps: int
    bitrate_kbps: int

    def describe(self, handle: int) -> str:
        size = f"width={self.width},height={self.height}"
        return (
            f"d3d11screencapturesrc monitor-handle={handle} show-cursor=true "
            f"! {GPU},framerate={self.fps}/1 ! {LEAKY_QUEUE} "
            f"! d3d11convert ! {GPU},format=NV12,{size} "
            f"! {encoder_element(self.encoder, self.bitrate_kbps, self.fps)} {ENCODE_TAIL}"
        )


def virtual_descriptions(
    device: str, encoder: str, width: int, height: int, fps: int, bitrate_kbps: int
) -> ScreenCapture:
    return ScreenCapture(device, encoder, width, height, fps, bitrate_kbps)


class ScreenPipeline(CapturePipeline):
    """Restarts by itself after the picture was taken away, which Windows does for the lock
    screen, administrator prompts, and changed display settings. The monitor stays."""

    self_healing = True

    def __init__(
        self,
        capture: ScreenCapture,
        on_unit: Callable[[EncodedUnit], None],
        *,
        handle: Callable[[str], int | None] = monitor_handle,
        **options: Any,
    ) -> None:
        super().__init__("", on_unit, **options)
        self._capture, self._handle = capture, handle
        self._started = float("inf")

    @property
    def has_frame(self) -> bool:
        # Frames always flow, so silence means a fault. But Windows needs seconds to turn the
        # monitor on, and the watchdog counts from before that.
        return time.monotonic() - self._started > FIRST_PICTURE_SECONDS

    def _start_encode(self) -> None:
        handle = self._handle(self._capture.device)
        if handle is None:
            raise ConsumerError("the virtual monitor is off")
        self.description = self._capture.describe(handle)
        super()._start_encode()
        self._started = time.monotonic()

    def encoder_error(self) -> str | None:
        if self._pipeline is None:
            return "screen capture is not running"
        return self._bus_error(self._pipeline)

    def capture_error(self) -> str | None:
        return None  # one pipeline: encoder_error covers it

    def restart_encoder(self) -> None:
        self._stop_encode()
        self._start_encode()


def make_pipeline(description: Any, on_unit: Callable[[EncodedUnit], None]) -> Any:
    if isinstance(description, ScreenCapture):
        return ScreenPipeline(description, on_unit)
    return shared_pipeline(description, on_unit)
