"""Minimal PipeWire consumer that makes Mutter create the virtual monitor.

Mutter sizes the virtual monitor from the consumer's caps. Verified on GNOME 49:
a fixed ``framerate=30/1`` fails with "no more input formats" (the pipeline never
prerolls), while ``max-framerate=30/1`` yields a 1280x720@30 monitor. P1.7
replaces the fakesink with the encoder chain.
"""

from __future__ import annotations

import os
from typing import Any

from padbridge import platform


class ConsumerError(RuntimeError):
    pass


def caps_for(width: int, height: int, fps: int) -> str:
    return f"video/x-raw,width={width},height={height},max-framerate={fps}/1"


def pipeline_description(node_id: int, width: int, height: int, fps: int) -> str:
    return (
        f"pipewiresrc path={node_id} do-timestamp=true "
        f"! {caps_for(width, height, fps)} ! fakesink sync=false async=false"
    )


def _gst() -> Any:
    try:
        import gi

        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
    except (ImportError, ValueError) as exc:
        raise ConsumerError("GStreamer Python bindings are not installed") from exc
    Gst.init(None)
    platform.drop_gstreamer_paths(os.environ)  # read by now
    return Gst


class PipeWireConsumer:
    def __init__(self, node_id: int, width: int, height: int, fps: int, *, gst: Any = None):
        self.description = pipeline_description(node_id, width, height, fps)
        self._gst = gst
        self._pipeline: Any = None

    def start(self) -> None:
        Gst = self._gst or _gst()
        try:
            self._pipeline = Gst.parse_launch(self.description)
        except Exception as exc:
            raise ConsumerError(f"cannot build capture pipeline: {exc}") from exc
        if self._pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            error = self.poll_error()
            self.close()
            raise ConsumerError(error or "capture pipeline failed to start")

    def poll_error(self) -> str | None:
        """Return the first pending pipeline error or end-of-stream, if any."""
        if self._pipeline is None:
            return None
        Gst = self._gst or _gst()
        bus = self._pipeline.get_bus()
        msg = bus.pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS)
        if msg is None:
            return None
        if msg.type == Gst.MessageType.EOS:
            return "capture stream ended"
        err, _debug = msg.parse_error()
        return f"capture pipeline error: {err.message}"

    def close(self) -> None:
        if self._pipeline is not None:
            Gst = self._gst or _gst()
            self._pipeline.set_state(Gst.State.NULL)
            self._pipeline = None
