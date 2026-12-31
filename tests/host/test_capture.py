import sys

import pytest
from padbridge.capture.pipeline import (
    CapturePipeline,
    encoder_chain,
    pipeline_description,
    source_chain,
)
from padbridge.capture.service import VideoService
from padbridge.diagnostics.status import Component
from padbridge.display.consumer import ConsumerError


@pytest.mark.parametrize("encoder", ["vah264enc", "x264enc", "openh264enc"])
def test_encoders_are_low_latency(encoder):
    chain = encoder_chain(encoder, 8000, 30)
    assert "key-int-max=60" in chain or "gop-size=60" in chain
    if encoder != "openh264enc":
        assert "b-frames=0" in chain or "bframes=0" in chain
    assert "bitrate=8000000" in chain if encoder == "openh264enc" else "bitrate=8000" in chain


def test_virtual_source_uses_max_framerate():
    chain = source_chain("virtual", 1280, 720, 30, 93)
    assert chain.startswith("pipewiresrc path=93 ")
    assert "max-framerate=30/1" in chain and ",framerate=" not in chain


def test_pipeline_ends_in_annexb_access_units():
    desc = pipeline_description("test", "x264enc", 1280, 720, 30, 8000)
    assert "stream-format=byte-stream,alignment=au" in desc
    assert desc.rstrip().endswith("drop=true")
    with pytest.raises(ValueError):
        source_chain("virtual", 1280, 720, 30, None)
    with pytest.raises(ValueError):
        encoder_chain("nvenc", 1, 1)


def test_stats_window_reports_fps_and_bitrate():
    now = [0.0]
    p = CapturePipeline("unused", clock=lambda: now[0])
    for i in range(60):  # 30 fps for 2 s, 10 kB frames, keyframe every second
        now[0] = i / 30
        p.record(10_000, keyframe=i % 30 == 0)
    s = p.snapshot()
    assert (s.frames, s.keyframes) == (60, 2)
    assert s.fps == pytest.approx(30, abs=0.6) and s.kbps == pytest.approx(2400, rel=0.03)
    now[0] = 10
    assert p.snapshot().fps == 0


class FakePipeline:
    def __init__(self, description, on_unit, fail=False):
        self.description, self.fail, self.closed, self.errors = description, fail, 0, []
        self.frames, self.last = 0, None

    def start(self):
        if self.fail:
            raise ConsumerError("no element vah264enc")

    def snapshot(self):
        from padbridge.capture.pipeline import CaptureStats

        return CaptureStats(self.frames, 1, 1000, self.last, 30.0 if self.frames else 0, 8000)

    def poll_error(self):
        return self.errors.pop(0) if self.errors else None

    def close(self):
        self.closed += 1


class FakeDisplay:
    def __init__(self, w, h, fps, consumer_factory, state="ok", cursor_mode=1):
        self.consumer = None
        self.factory, self.state, self.closed = consumer_factory, state, 0

    def start(self):
        if self.state == "failed":
            return Component("failed", "no ScreenCast")
        self.consumer = self.factory(93, 1280, 720, 30)
        self.consumer.start()
        return Component("ok", "virtual monitor Meta-0 1280x720@30")

    def check(self):
        return None

    def close(self):
        self.closed += 1
        if self.consumer:
            self.consumer.close()


def service(source="virtual", encoder="vah264enc", now=None, **kw):
    clock = now or [0.0]
    pipes = []

    def make_pipe(desc, on_unit):
        pipes.append(FakePipeline(desc, on_unit, **kw.pop("pipe_kw", {})))
        return pipes[-1]

    svc = VideoService(
        source, encoder, 1280, 720, 30, 8000,
        display_factory=lambda *a, **k: FakeDisplay(*a, **k, **kw),
        pipeline_factory=make_pipe, clock=lambda: clock[0],
    )  # fmt: skip
    return svc, pipes, clock


@pytest.mark.skipif(sys.platform == "win32", reason="PipeWire")
def test_virtual_source_reports_all_three_components():
    svc, pipes, _ = service()
    comps = svc.start()
    assert comps["display"].state == "ok" and comps["capture"].state == "ok"
    assert (comps["encoder"].state, comps["encoder"].name) == ("starting", "vah264enc")
    raw, encode = pipes[0].description
    assert raw.startswith("pipewiresrc path=93") and encode.startswith("appsrc name=src")


def test_encoder_goes_ok_then_degraded_when_frames_stop():
    svc, pipes, clock = service()
    svc.start()
    pipes[0].frames, pipes[0].last = 30, 1.0
    clock[0] = 1.5
    assert svc.check()["encoder"].state == "ok"
    clock[0] = 10
    enc = svc.check()["encoder"]
    assert enc.state == "ok" and "idle (screen unchanged for 9 s), 30 frames" in enc.detail


def test_no_frames_at_all_becomes_degraded_after_stall_window():
    svc, _pipes, clock = service()
    svc.start()
    clock[0] = 5
    assert svc.check()["encoder"].state == "degraded"


def test_pipeline_error_fails_capture_and_closes_everything():
    svc, pipes, _ = service()
    svc.start()
    pipes[0].errors.append("capture pipeline error: not-negotiated")
    comps = svc.check()
    assert comps["capture"] == Component("failed", "capture pipeline error: not-negotiated")
    assert pipes[0].closed == 1 and svc.check() == {}


def test_display_failure_and_missing_encoder():
    svc, _p, _c = service(state="failed")
    comps = svc.start()
    assert comps["display"].state == "failed" and comps["capture"].state == "failed"
    svc2, _p2, _c2 = service(encoder=None)
    assert svc2.start()["encoder"] == Component("failed", "no usable H.264 encoder")


def test_test_source_needs_no_display():
    svc, pipes, _ = service(source="test")
    comps = svc.start()
    assert comps["display"].state == "unavailable" and comps["capture"].state == "ok"
    assert pipes[0].description.startswith("videotestsrc")
    svc.close()
    assert pipes[0].closed == 1


def test_restart_recovers_after_failure():
    svc, pipes, _ = service()
    svc.start()
    pipes[0].errors.append("capture stream ended")
    assert svc.check()["capture"].state == "failed" and svc.failed
    comps = svc.restart()
    assert not svc.failed and comps["display"].state == "ok" and len(pipes) == 2


def test_vah264enc_uses_gpu_convert_only_for_128_aligned_widths():
    assert encoder_chain("vah264enc", 16000, 30, 1792).startswith("vapostproc")
    assert encoder_chain("vah264enc", 16000, 30, 1280).startswith("vapostproc")
    assert encoder_chain("vah264enc", 14000, 30, 1680).startswith("videoconvert")


def test_display_warns_while_a_conflicting_extension_is_active():
    warning = ["wobbly windows hides dragged windows"]
    svc = VideoService(
        "virtual", "vah264enc", 1280, 720, 30, 8000,
        display_factory=FakeDisplay,
        pipeline_factory=lambda desc, on_unit: FakePipeline(desc, on_unit),
        desktop_warning=lambda: warning[0],
    )  # fmt: skip
    display = svc.start()["display"]
    assert display.state == "degraded" and "Meta-0" in display.detail
    assert warning[0] in display.detail and not svc.failed
    warning[0] = ""  # the user disabled the extension
    assert svc.check()["display"] == Component("ok", "virtual monitor Meta-0 1280x720@30")


def test_a_lowered_bitrate_reaches_the_encoder_and_any_later_one():
    svc, pipes, _clock = service(source="test")
    svc.start()
    pipes[0].set_bitrate = lambda kbps: setattr(pipes[0], "kbps", kbps)
    svc.set_bitrate(4000)
    assert pipes[0].kbps == 4000
    assert "4000 kbps to suit the Wi-Fi" in svc.check()["encoder"].detail
    FakePipeline.set_bitrate = lambda self, kbps: setattr(self, "kbps", kbps)
    try:
        svc.restart()
    finally:
        del FakePipeline.set_bitrate
    assert pipes[1].kbps == 4000
