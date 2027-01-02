"""``padbridge loopback`` and ``padbridge play``: PCM between pipes and the PC's sound output.

Each runs as its own process, like pw-record and pw-play on Linux, so that a stuck sound
driver cannot stall the host.
"""

from __future__ import annotations

import array
import contextlib
import math
import os
import sys
import time
from collections import deque
from typing import Any

PCM = "audio/x-raw,format=S16LE,rate=48000,channels=2"
NOISE = 3 / 32768  # what an idle 16-bit driver adds
METER_SECONDS = 0.25
AGREEING = 8  # blocks
READ = 4096


class Leveler:
    """Undoes the PC output's volume in what was captured from it.

    Most drivers apply the volume before the capture, some after it. Windows' meter always
    shows the level before the volume, which tells the two apart. The meter is late by a few
    blocks, so it only decides between them, over many blocks: a gain that followed
    it would jump with every beat of music.
    """

    def __init__(self, clock: Any = time.monotonic) -> None:
        self._clock = clock
        self._peaks: deque[tuple[float, float, float]] = deque()
        self._lowered = False  # the captured sound already has the volume in it
        self._against = 0  # blocks in a row that say otherwise
        self._gain = 1.0

    def _observe(self, peak: float, volume: float, meter: float) -> None:
        now = self._clock()
        self._peaks.append((now, peak, meter))
        while now - self._peaks[0][0] > METER_SECONDS:
            self._peaks.popleft()
        captured = max(p for _, p, _ in self._peaks)
        real = max(m for _, _, m in self._peaks)
        if captured <= NOISE or real <= NOISE:
            return
        lowered = captured / real < math.sqrt(volume)  # nearer to the volume than to 1
        self._against = self._against + 1 if lowered != self._lowered else 0
        if self._against >= AGREEING:
            self._lowered, self._against = lowered, 0

    def convert(self, samples: array.array, volume_db: float, meter: float) -> bytes:
        peak = max(max(samples, default=0.0), -min(samples, default=0.0))
        volume = 10 ** (min(volume_db, 0.0) / 20)
        self._observe(peak, volume, meter)
        before, self._gain = self._gain, 1 / volume if self._lowered else 1.0
        if peak <= NOISE * volume:
            return bytes(2 * len(samples))
        step = (self._gain - before) / max(1, len(samples))  # a change glides, without a click
        return array.array("h", [
            int(min(max(s * (before + step * i), -1.0), 1.0) * 32767)
            for i, s in enumerate(samples)
        ]).tobytes()  # fmt: skip


def _gst() -> Any:
    from padbridge.display.consumer import _gst as load

    return load()


def _wait(pipeline: Any, Gst: Any, seconds: float) -> bool:
    kinds = Gst.MessageType.ERROR | Gst.MessageType.EOS
    return pipeline.get_bus().timed_pop_filtered(int(seconds * Gst.SECOND), kinds) is not None


def capture() -> int:
    """Ends when the default output changes; the host then starts it again."""
    sys.coinit_flags = 0  # multithreaded: read when comtypes is imported, for GStreamer's thread
    import comtypes
    from pycaw.pycaw import AudioUtilities, IAudioMeterInformation

    Gst = _gst()
    device = AudioUtilities.GetSpeakers()
    if device is None:
        return 1
    volume = device.EndpointVolume
    meter = device._dev.Activate(
        IAudioMeterInformation._iid_, comtypes.CLSCTX_ALL, None
    ).QueryInterface(IAudioMeterInformation)
    pipeline = Gst.parse_launch(
        f'wasapi2src loopback=true low-latency=true device="{device.id}" '
        "! audioconvert dithering=none ! audioresample "
        "! audio/x-raw,format=F32LE,rate=48000,channels=2 "
        "! appsink name=sink sync=false emit-signals=true max-buffers=20 drop=true"
    )
    out = os.fdopen(sys.stdout.fileno(), "wb", buffering=0, closefd=False)
    leveler = Leveler()

    def on_sample(sink: Any) -> Any:
        buffer = sink.emit("pull-sample").get_buffer()
        samples = array.array("f", buffer.extract_dup(0, buffer.get_size()))
        try:
            out.write(leveler.convert(samples, volume.GetMasterVolumeLevel(), meter.GetPeakValue()))
        except (OSError, ValueError):
            return Gst.FlowReturn.EOS
        return Gst.FlowReturn.OK

    pipeline.get_by_name("sink").connect("new-sample", on_sample)
    pipeline.set_state(Gst.State.PLAYING)
    try:
        while not _wait(pipeline, Gst, 1.0):
            current = AudioUtilities.GetSpeakers()
            if current is None or current.id != device.id:
                break
    finally:
        pipeline.set_state(Gst.State.NULL)
    return 0


def play() -> int:
    """PCM from stdin on the default output."""
    Gst = _gst()
    pipeline = Gst.parse_launch(
        f"appsrc name=src is-live=true format=time do-timestamp=true caps={PCM},layout=interleaved "
        "! queue max-size-time=200000000 leaky=downstream ! audioconvert ! audioresample "
        "! wasapi2sink sync=false"
    )
    source = pipeline.get_by_name("src")
    pipeline.set_state(Gst.State.PLAYING)
    stdin = os.fdopen(sys.stdin.fileno(), "rb", buffering=0, closefd=False)
    left = b""
    try:
        while data := stdin.read(READ):
            data = left + data
            whole = len(data) - len(data) % 4
            left = data[whole:]
            source.emit("push-buffer", Gst.Buffer.new_wrapped(data[:whole]))
            if _wait(pipeline, Gst, 0):
                return 1
    except KeyboardInterrupt:
        pass
    finally:
        with contextlib.suppress(Exception):
            pipeline.set_state(Gst.State.NULL)
    return 0
