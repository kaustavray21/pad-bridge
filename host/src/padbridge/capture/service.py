"""Owns the video source: virtual monitor + encoder, or a test pattern + encoder.

Reports the display, capture, and encoder components (PROTOCOL.md §9). Sending
encoded access units to the tablet starts with P1.8, after the client's geometry.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from padbridge.capture.pipeline import (
    EncodedUnit,
    make_pipeline,
    pipeline_description,
    virtual_descriptions,
)
from padbridge.diagnostics.status import Component
from padbridge.display.consumer import ConsumerError
from padbridge.display.manager import VirtualDisplay

log = logging.getLogger("padbridge.capture")

STALL_SECONDS = 3.0  # only for the first frame; later gaps mean an idle desktop
SOURCES = ("virtual", "test")


class VideoService:
    """Blocking API, used from worker threads via asyncio.to_thread."""

    def __init__(
        self,
        source: str,
        encoder: str | None,
        width: int,
        height: int,
        fps: int,
        bitrate_kbps: int,
        *,
        on_unit: Callable[[EncodedUnit], None] = lambda unit: None,
        display_factory: Callable[..., Any] = VirtualDisplay,
        pipeline_factory: Callable[..., Any] = make_pipeline,
        clock: Callable[[], float] = time.monotonic,
        cursor_mode: int = 1,
        desktop_warning: Callable[[], str] = lambda: "",
    ) -> None:
        self._desktop_warning = desktop_warning
        self._warning = ""
        self._display_base: Component | None = None
        self.cursor_mode = cursor_mode
        if source not in SOURCES:
            raise ValueError(f"unknown video source {source!r}")
        self.source, self.encoder = source, encoder
        self.width, self.height, self.fps, self.bitrate_kbps = width, height, fps, bitrate_kbps
        self._on_unit = on_unit
        self._display_factory = display_factory
        self._pipeline_factory = pipeline_factory
        self._clock = clock
        self._display: Any = None
        self.pipeline: Any = None
        self._started_at = 0.0
        self._failed = False

    @property
    def failed(self) -> bool:
        return self._failed

    def restart(self) -> dict[str, Component]:
        """Tear down whatever is left and start again (monitor recovery)."""
        self.close()
        self._failed = False
        return self.start()

    @property
    def input_backend(self) -> Any:
        """Touch/pointer backend for the virtual monitor, or None (test source, failures)."""
        return self._display.input_backend if self._display is not None else None

    @property
    def size(self) -> str:
        return f"{self.width}x{self.height}@{self.fps}"

    def _make_pipeline(self, node_id: int | None) -> Any:
        assert self.encoder is not None
        args = (self.encoder, self.width, self.height, self.fps, self.bitrate_kbps)
        if self.source == "virtual":
            assert node_id is not None
            description: Any = virtual_descriptions(node_id, *args)
        else:
            description = pipeline_description(self.source, *args, node_id)
        self.pipeline = self._pipeline_factory(description, self._on_unit)
        return self.pipeline

    def start(self) -> dict[str, Component]:
        if self.encoder is None:
            self._failed = True
            reason = "no usable H.264 encoder"
            return {
                "display": Component("unavailable", reason),
                "capture": Component("unavailable", reason),
                "encoder": Component("failed", reason),
            }
        self._started_at = self._clock()
        if self.source == "test":
            try:
                self._make_pipeline(None).start()
            except ConsumerError as exc:
                return self._fail(str(exc), display=Component("unavailable", "test pattern source"))
            return {
                "display": Component("unavailable", "test pattern source (video.source = test)"),
                "capture": Component("ok", f"videotestsrc {self.size}"),
                "encoder": self._encoder_component(),
            }
        self._display = self._display_factory(
            self.width, self.height, self.fps, cursor_mode=self.cursor_mode,
            consumer_factory=lambda node, w, h, fps: self._make_pipeline(node),
        )  # fmt: skip
        display = self._display.start()
        if display.state == "failed":
            return self._fail(display.detail, display=display)
        self._display_base = display
        return {
            "display": self._display_component(display),
            "capture": Component("ok", f"PipeWire virtual monitor {self.size}"),
            "encoder": self._encoder_component(),
        }

    def _fail(self, detail: str, *, display: Component) -> dict[str, Component]:
        self._failed = True
        self.close()
        return {
            "display": display,
            "capture": Component("failed", detail),
            "encoder": Component(
                "unavailable", f"{self.encoder} not running", name=self.encoder or ""
            ),
        }

    def _encoder_component(self) -> Component:
        stats = self.pipeline.snapshot()
        settings = f"{self.size}, {self.bitrate_kbps} kbps target"
        if stats.frames == 0:
            if self._clock() - self._started_at > STALL_SECONDS:
                return Component("degraded", f"no frames yet; {settings}", name=self.encoder)
            return Component("starting", settings, name=self.encoder)
        age = self._clock() - (stats.last_frame_at or 0)
        if age > STALL_SECONDS:
            # Mutter sends frames only on screen changes; pipeline errors are reported
            # separately by check(), so a quiet encoder means an unchanged screen.
            idle = f"idle (screen unchanged for {age:.0f} s), {stats.frames} frames"
            return Component("ok", f"{idle}; {settings}", name=self.encoder)
        rate = f"{stats.fps:.1f} fps, {stats.kbps / 1000:.1f} Mbit/s, {stats.frames} frames"
        catchups = getattr(self, "feed_overflows", lambda: 0)()
        if catchups:
            rate += f", {catchups} tablet catch-ups"
        skipped = getattr(self.pipeline, "skipped", 0)
        if skipped:
            rate += f", {skipped} empty/corrupt source frames skipped"
        return Component("ok", f"{rate}; {settings}", name=self.encoder)

    def check(self) -> dict[str, Component]:
        """Current capture/encoder (and display, on failure) components."""
        if self._failed or self.pipeline is None:
            return {}
        error = self._display.check() if self._display else None
        if error is None:
            message = self.pipeline.poll_error()
            error = Component("failed", message) if message else None
        if error is not None:
            return self._fail(error.detail, display=Component("failed", error.detail))
        components = {"encoder": self._encoder_component()}
        if self._display_base is not None:
            components["display"] = self._display_component(self._display_base)
        return components

    def _display_component(self, display: Component) -> Component:
        """The display's state, degraded while the desktop is known to break its picture."""
        warning = self._desktop_warning()
        if warning != self._warning:
            self._warning = warning
            if warning:
                log.warning("desktop conflict", extra={"fields": {"detail": warning}})
            else:
                log.info("desktop conflict cleared")
        return Component("degraded", f"{display.detail}; {warning}") if warning else display

    def close(self) -> None:
        self._display_base = None
        if self._display is not None:
            self._display.close()  # closes the pipeline too (it is the display's consumer)
            self._display = None
        elif self.pipeline is not None:
            self.pipeline.close()
        self.pipeline = None
