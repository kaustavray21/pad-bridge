import pytest
from padbridge.capture.pipeline import CaptureStats
from padbridge.capture.service import CAPTURE_ATTEMPTS, VideoService
from padbridge.diagnostics.status import Component
from padbridge.display.consumer import ConsumerError
from padbridge.input.touch import TouchInjector


class Bridged:
    self_healing = True
    has_frame = True

    def __init__(self, clock):
        self.clock = clock
        self.encoder_down = self.capture_down = ""
        self.encoder_restarts = self.capture_restarts = self.closed = 0
        self.refuse = False
        self.stuck = False

    def start(self):
        pass

    def snapshot(self):
        return CaptureStats(5, 1, 100, 0.0 if self.stuck else self.clock[0], 2.0, 100)

    def encoder_error(self):
        error, self.encoder_down = self.encoder_down, ""
        return error

    def capture_error(self):
        error, self.capture_down = self.capture_down, ""
        return error

    def restart_encoder(self):
        if self.refuse:
            raise ConsumerError("still broken")
        self.encoder_restarts += 1

    def restart_capture(self):
        self.capture_restarts += 1

    def close(self):
        self.closed += 1


class Display:
    def __init__(self, w, h, fps, consumer_factory, cursor_mode=1):
        self.consumer = consumer_factory(93, w, h, fps)

    def start(self):
        return Component("ok", "monitor")

    def check(self):
        return None

    def close(self):
        self.consumer.close()


@pytest.fixture
def running():
    clock = [1.0]
    pipe = Bridged(clock)
    svc = VideoService(
        "virtual", "vah264enc", 1280, 720, 30, 8000,
        display_factory=Display, pipeline_factory=lambda *a: pipe, clock=lambda: clock[0],
    )  # fmt: skip
    svc.start()
    return svc, pipe, clock


def test_encoder_error_restarts_only_the_encoder(running):
    svc, pipe, _clock = running
    pipe.encoder_down = "VA error"
    components = svc.check()
    assert components["encoder"].state == "failed"
    assert components["display"].state == "ok" and components["capture"].state == "ok"
    assert svc.encoder_restart_due and not svc.failed
    assert svc.restart_encoder().state == "starting"
    assert (pipe.encoder_restarts, pipe.closed) == (1, 0)


def test_stuck_encoder_is_detected(running):
    svc, pipe, clock = running
    pipe.stuck = True
    clock[0] = 5.0
    assert "produced nothing" in svc.check()["encoder"].detail
    assert svc.encoder_restart_due


def test_encoder_retries_back_off_and_never_remove_the_monitor(running):
    svc, pipe, clock = running
    pipe.refuse = True
    pipe.encoder_down = "VA error"
    tries = []
    for second in range(1, 41):
        clock[0] = float(second)
        svc.check()
        if svc.encoder_restart_due:
            svc.restart_encoder()
            tries.append(second)
    assert tries == [1, 3, 8, 18, 28, 38]
    assert not svc.failed and pipe.closed == 0


def test_capture_error_restarts_only_capture(running):
    svc, pipe, _clock = running
    pipe.capture_down = "stream error"
    components = svc.check()
    assert components["capture"].state == "starting" and not svc.encoder_restart_due
    assert (pipe.capture_restarts, pipe.closed) == (1, 0)


def test_capture_that_keeps_failing_falls_back_to_a_new_monitor(running):
    svc, pipe, clock = running
    for _ in range(CAPTURE_ATTEMPTS + 1):
        clock[0] += 11
        pipe.capture_down = "stream error"
        svc.check()
    assert svc.failed and pipe.closed


def test_touch_uses_logical_pixels_on_a_scaled_monitor():
    touch = TouchInjector(None, 1792, 1280)
    touch.scale = 2.0
    assert touch.to_monitor(0.5, 0.5) == (448, 320)
