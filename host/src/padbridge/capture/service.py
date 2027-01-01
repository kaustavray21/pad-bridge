"""Owns the video source: virtual monitor + encoder, or a test pattern + encoder.

Reports the display, capture, and encoder components (PROTOCOL.md §9). Sending
encoded access units to the tablet starts with P1.8, after the client's geometry.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from padbridge.backends import (
    VirtualDisplay,
    capture_detail,
    make_pipeline,
    virtual_descriptions,
)
from padbridge.capture.pipeline import (
    EncodedUnit,
    pipeline_description,
)
from padbridge.diagnostics.status import Component
from padbridge.display.consumer import ConsumerError

log = logging.getLogger("padbridge.capture")

STALL_SECONDS = 3.0  # without a source frame: an idle desktop. With one: a stuck encoder,
# because the bridged pipeline repeats the last frame every 0.5 s.
RESTART_BACKOFF = (0.0, 2.0, 5.0, 10.0)
STABLE_SECONDS = 15.0
CAPTURE_ATTEMPTS = 4  # then recreate the monitor as the last resort
SOURCES = ("virtual", "test")


class Restarter:
    """When to restart one failed part of the pipeline."""

    def __init__(self) -> None:
        self.error = ""
        self.attempts = 0
        self.last_try = float("-inf")

    def failed(self, error: str) -> None:
        self.error = error

    def due(self, now: float) -> bool:
        wait = RESTART_BACKOFF[min(self.attempts, len(RESTART_BACKOFF) - 1)]
        return bool(self.error) and now - self.last_try >= wait

    def attempt(self, now: float) -> None:
        self.attempts += 1
        self.last_try, self.error = now, ""

    def settle(self, now: float) -> None:
        if not self.error and now - self.last_try >= STABLE_SECONDS:
            self.attempts = 0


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
        layout: Any = None,
    ) -> None:
        self._display_options = {} if layout is None else {"layout": layout}
        self._encoder_fault, self._capture_fault = Restarter(), Restarter()
        self._desktop_warning = desktop_warning
        self._warning = ""
        self._display_base: Component | None = None
        self.cursor_mode = cursor_mode
        if source not in SOURCES:
            raise ValueError(f"unknown video source {source!r}")
        self.source, self.encoder = source, encoder
        self.width, self.height, self.fps, self.bitrate_kbps = width, height, fps, bitrate_kbps
        self.live_kbps = bitrate_kbps  # lower than bitrate_kbps on a slow wireless link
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

    def connector(self) -> str | None:
        """The virtual monitor's name on the desktop."""
        monitor = getattr(self._display, "monitor", None)
        return monitor.connector if monitor is not None else None

    def area(self) -> tuple[float, float, float, float] | None:
        """Where the virtual monitor is on the desktop: x, y, width, height."""
        display = self._display
        return display.area() if display is not None else None

    @property
    def input_scale(self) -> float:
        return getattr(self._display, "scale", 1.0)

    @property
    def encoder_restart_due(self) -> bool:
        return not self._failed and self._encoder_fault.due(self._clock())

    def restart_encoder(self) -> Component:
        """Replace only the encoder. The caller starts a new stream epoch first."""
        fault, reason = self._encoder_fault, self._encoder_fault.error
        fault.attempt(self._clock())
        log.warning("restarting encoder", extra={"fields": {"detail": reason}})
        try:
            self.pipeline.restart_encoder()
        except ConsumerError as exc:
            fault.failed(str(exc))
            return Component("failed", str(exc), name=self.encoder or "")
        return Component("starting", f"restarted after: {reason}", name=self.encoder or "")

    def _supervise_encoder(self) -> Component:
        fault, now = self._encoder_fault, self._clock()
        error = self.pipeline.encoder_error()
        if not error and not fault.error and self.pipeline.has_frame:
            last = self.pipeline.snapshot().last_frame_at or 0.0
            if now - max(last, self._started_at, fault.last_try) > STALL_SECONDS:
                error = f"encoder produced nothing for {STALL_SECONDS:g} s"
        if error and not fault.error:
            fault.failed(error)
        fault.settle(now)
        if fault.error:
            return Component("failed", fault.error, name=self.encoder or "")
        return self._encoder_component()

    def _supervise_capture(self) -> Component:
        fault, now = self._capture_fault, self._clock()
        if not fault.error and (error := self.pipeline.capture_error()):
            fault.failed(error)
        if fault.due(now) and fault.attempts < CAPTURE_ATTEMPTS:
            reason = fault.error
            fault.attempt(now)
            log.warning("restarting capture", extra={"fields": {"detail": reason}})
            try:
                self.pipeline.restart_capture()
            except ConsumerError as exc:
                fault.failed(str(exc))
            else:
                return Component("starting", f"restarted after: {reason}")
        fault.settle(now)
        if fault.error:
            return Component("failed", fault.error)
        return Component("ok", f"{capture_detail} {self.size}")

    @property
    def size(self) -> str:
        return f"{self.width}x{self.height}@{self.fps}"

    def set_bitrate(self, kbps: int) -> None:
        """Fit the running encoder to the link; also used by encoders started later."""
        self.live_kbps = kbps
        if (pipeline := self.pipeline) is not None:
            pipeline.set_bitrate(kbps)

    def _make_pipeline(self, node_id: int | None) -> Any:
        assert self.encoder is not None
        args = (self.encoder, self.width, self.height, self.fps, self.bitrate_kbps)
        if self.source == "virtual":
            assert node_id is not None
            description: Any = virtual_descriptions(node_id, *args)
        else:
            description = pipeline_description(self.source, *args, node_id)
        self.pipeline = self._pipeline_factory(description, self._on_unit)
        if self.live_kbps != self.bitrate_kbps:
            self.pipeline.set_bitrate(self.live_kbps)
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
        self._encoder_fault, self._capture_fault = Restarter(), Restarter()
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
            **self._display_options,
            consumer_factory=lambda node, w, h, fps: self._make_pipeline(node),
        )  # fmt: skip
        display = self._display.start()
        if display.state == "failed":
            return self._fail(display.detail, display=display)
        self._display_base = display
        return {
            "display": self._display_component(display),
            "capture": Component("ok", f"{capture_detail} {self.size}"),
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
        if self.live_kbps != self.bitrate_kbps:
            settings += f", {self.live_kbps} kbps to suit the Wi-Fi"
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
        components: dict[str, Component] = {}
        if error is None:
            if getattr(self.pipeline, "self_healing", False):
                components["capture"] = self._supervise_capture()
                fault = self._capture_fault
                if fault.error and fault.attempts >= CAPTURE_ATTEMPTS:
                    error = Component("failed", fault.error)
            elif message := self.pipeline.poll_error():
                error = Component("failed", message)
        if error is not None:
            return self._fail(error.detail, display=Component("failed", error.detail))
        if "capture" in components:
            components["encoder"] = self._supervise_encoder()
        else:
            components["encoder"] = self._encoder_component()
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
