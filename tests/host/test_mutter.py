"""Display lifecycle tests with fake D-Bus, GStreamer, and DisplayConfig."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

import pytest
from padbridge.display.consumer import ConsumerError, caps_for, pipeline_description
from padbridge.linux.display.displayconfig import MonitorInfo, parse_virtual_monitors
from padbridge.linux.display.manager import VirtualDisplay
from padbridge.linux.display.mutter import (
    BUS_NAME,
    SCREENCAST_IFACE,
    SESSION_IFACE,
    STREAM_IFACE,
    MutterUnavailable,
    MutterVirtualMonitor,
)

SESSION = "/org/gnome/Mutter/ScreenCast/Session/u1"
STREAM = "/org/gnome/Mutter/ScreenCast/Stream/u1"


@dataclass
class Result:
    value: object

    def unpack(self):
        return self.value


class FakeVariant:
    def __init__(self, sig, value):
        self.sig, self.value = sig, value

    def unpack(self):
        return self.value


class FakeContext:
    def iteration(self, may_block):
        return False


class FakeGLib:
    Variant = FakeVariant

    class MainContext:
        @staticmethod
        def default():
            return FakeContext()


FAKE_GIO = (None, FakeGLib)


class FakeConnection:
    """Answers like Mutter; emits PipeWireStreamAdded(node) when Start is called."""

    def __init__(self, fail_on=None, node=93, emit=True):
        self.calls, self.fail_on, self.node, self.emit = [], fail_on, node, emit
        self.subscriptions, self.unsubscribed = {}, []

    def call_sync(self, bus, path, interface, method, parameters, *unused):
        self.calls.append((bus, path, interface, method))
        if method == self.fail_on:
            raise RuntimeError(f"{method} failed")
        if method == "CreateSession":
            return Result((SESSION,))
        if method == "RecordVirtual":
            return Result((STREAM,))
        if method == "Start" and self.emit:
            for callback in self.subscriptions.values():
                callback(self, BUS_NAME, STREAM, STREAM_IFACE, "PipeWireStreamAdded",
                         FakeVariant("(u)", (self.node,)), None)  # fmt: skip
        return Result(())

    def signal_subscribe(self, sender, iface, signal, path, arg0, flags, callback):
        assert (iface, signal, path) == (STREAM_IFACE, "PipeWireStreamAdded", STREAM)
        sub = len(self.subscriptions) + 1
        self.subscriptions[sub] = callback
        return sub

    def signal_unsubscribe(self, sub):
        self.unsubscribed.append(sub)


def methods(conn):
    return [(c[2], c[3]) for c in conn.calls]


def test_start_subscribes_before_start_and_returns_node():
    conn = FakeConnection()
    monitor = MutterVirtualMonitor(connection=conn, gio=FAKE_GIO).start()
    assert (monitor.session_path, monitor.stream_path, monitor.node_id) == (SESSION, STREAM, 93)
    assert methods(conn) == [
        (SCREENCAST_IFACE, "CreateSession"),
        (SESSION_IFACE, "RecordVirtual"),
        (SESSION_IFACE, "Start"),
    ]
    assert all(c[0] == BUS_NAME for c in conn.calls)


def test_close_stops_stream_then_session_and_is_idempotent():
    conn = FakeConnection()
    display = MutterVirtualMonitor(connection=conn, gio=FAKE_GIO)
    display.start()
    display.close()
    display.close()
    assert methods(conn)[-2:] == [(STREAM_IFACE, "Stop"), (SESSION_IFACE, "Stop")]
    assert conn.unsubscribed == [1]
    assert not display.started


@pytest.mark.parametrize("failing", ["RecordVirtual", "Start"])
def test_partial_setup_is_cleaned_up(failing):
    """Regression: a failure after CreateSession must still stop the session."""
    conn = FakeConnection(fail_on=failing)
    display = MutterVirtualMonitor(connection=conn, gio=FAKE_GIO)
    with pytest.raises(MutterUnavailable, match=f"{failing} failed"):
        display.start()
    assert methods(conn)[-1] == (SESSION_IFACE, "Stop")
    assert not display.started


def test_missing_node_signal_times_out_and_cleans_up():
    conn = FakeConnection(emit=False)
    display = MutterVirtualMonitor(connection=conn, gio=FAKE_GIO, node_timeout=0.05)
    with pytest.raises(MutterUnavailable, match="did not announce a PipeWire node"):
        display.start()
    assert methods(conn)[-1] == (SESSION_IFACE, "Stop")


def test_consumer_caps_use_max_framerate_not_fixed_rate():
    # A fixed framerate fails negotiation on GNOME 49 ("no more input formats").
    assert caps_for(1280, 720, 30) == "video/x-raw,width=1280,height=720,max-framerate=30/1"
    desc = pipeline_description(93, 1280, 720, 30)
    assert desc.startswith("pipewiresrc path=93 ")
    assert " framerate=" not in desc and ",framerate=" not in desc


def mode(width, height, refresh, current):
    return ("id", width, height, refresh, 1.0, [1.0], {"is-current": current} if current else {})


def test_parse_virtual_monitors_reports_current_mode_of_meta_outputs():
    state = (
        1,
        [
            (("eDP-1", "AUO", "x", "0"), [mode(1920, 1080, 60.0, True)], {}),
            (("Meta-0", "MetaVendor", "Virtual remote monitor", "1"),
             [mode(1920, 1080, 60.0, False), mode(1280, 720, 30.0, True)], {}),
        ],
        [],
        {},
    )  # fmt: skip
    assert parse_virtual_monitors(state) == [MonitorInfo("Meta-0", 1280, 720, 30.0)]


class FakeMutter:
    def __init__(self, fail=False):
        self.fail, self.closed = fail, 0

    def start(self):
        if self.fail:
            raise MutterUnavailable("no ScreenCast")

        class Stream:
            node_id = 93

        return Stream()

    def close(self):
        self.closed += 1


class FakeConsumer:
    instances: ClassVar[list[FakeConsumer]] = []

    def __init__(self, node, w, h, fps, fail=False, errors=()):
        self.args, self.fail, self.errors, self.closed = (node, w, h, fps), fail, list(errors), 0
        FakeConsumer.instances.append(self)

    def start(self):
        if self.fail:
            raise ConsumerError("no more input formats")

    def poll_error(self):
        return self.errors.pop(0) if self.errors else None

    def close(self):
        self.closed += 1


def make_display(monitors_after, *, mutter=None, consumer_kwargs=None, timeout=0.3):
    calls = {"n": 0}

    def list_monitors():
        calls["n"] += 1
        return [] if calls["n"] == 1 else monitors_after

    return VirtualDisplay(
        1280, 720, 30,
        mutter=mutter or FakeMutter(),
        consumer_factory=lambda *a: FakeConsumer(*a, **(consumer_kwargs or {})),
        list_monitors=list_monitors,
        appear_timeout=timeout,
    )  # fmt: skip


def test_display_ok_when_monitor_appears_at_requested_size():
    display = make_display([MonitorInfo("Meta-0", 1280, 720, 30.0)])
    state = display.start()
    assert (state.state, state.detail) == ("ok", "virtual monitor Meta-0 1280x720@30")
    assert FakeConsumer.instances[-1].args == (93, 1280, 720, 30)


def test_display_degraded_when_size_differs():
    state = make_display([MonitorInfo("Meta-0", 1920, 1080, 60.0)]).start()
    assert state.state == "degraded" and "requested 1280x720@30" in state.detail


def test_display_failed_when_no_monitor_appears_and_everything_is_closed():
    mutter = FakeMutter()
    state = make_display([], mutter=mutter, timeout=0.2).start()
    assert state.state == "failed" and "did not create a virtual monitor" in state.detail
    assert mutter.closed == 1 and FakeConsumer.instances[-1].closed == 1


def test_display_failed_when_mutter_or_consumer_fails():
    assert make_display([], mutter=FakeMutter(fail=True)).start().detail == "no ScreenCast"
    mutter = FakeMutter()
    state = make_display([], mutter=mutter, consumer_kwargs={"fail": True}).start()
    assert (state.state, state.detail) == ("failed", "no more input formats")
    assert mutter.closed == 1


def test_check_reports_capture_loss_once_and_closes():
    mutter = FakeMutter()
    display = make_display(
        [MonitorInfo("Meta-0", 1280, 720, 30.0)],
        mutter=mutter,
        consumer_kwargs={"errors": [None, "capture stream ended"]},
    )
    assert display.start().state == "ok"
    lost = display.check()
    assert (lost.state, lost.detail) == ("failed", "capture stream ended")
    assert mutter.closed == 1 and display.check() is None


def test_check_detects_monitor_removed_by_gnome_and_closes():
    mutter = FakeMutter()
    listing = {"now": [MonitorInfo("Meta-0", 1280, 720, 30.0)]}
    calls = {"n": 0}

    def list_monitors():
        calls["n"] += 1
        return [] if calls["n"] == 1 else listing["now"]

    display = VirtualDisplay(
        1280, 720, 30, mutter=mutter, consumer_factory=lambda *a: FakeConsumer(*a),
        list_monitors=list_monitors, appear_timeout=0.3,
    )  # fmt: skip
    assert display.start().state == "ok"
    assert display.check() is None  # still present
    listing["now"] = []  # GNOME removed it
    lost = display.check()
    assert lost.state == "failed" and "removed by GNOME" in lost.detail
    assert mutter.closed == 1 and display.check() is None


def test_check_ignores_failed_monitor_queries():
    calls = {"n": 0}

    def list_monitors():
        calls["n"] += 1
        if calls["n"] == 1:
            return []
        if calls["n"] == 2:
            return [MonitorInfo("Meta-0", 1280, 720, 30.0)]
        raise RuntimeError("D-Bus timeout")

    display = VirtualDisplay(
        1280, 720, 30, mutter=FakeMutter(), consumer_factory=lambda *a: FakeConsumer(*a),
        list_monitors=list_monitors, appear_timeout=0.3,
    )  # fmt: skip
    assert display.start().state == "ok"
    assert display.check() is None  # query failed: keep running
