"""Server lifecycle tests using the Python ClientHandshake as a stand-in tablet."""

import asyncio
import contextlib

import pytest
from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.framing import Channel, FrameDecoder, encode_frame
from padbridge.protocol.handshake import ClientHandshake
from padbridge.protocol.messages import decode_message, encode_message
from padbridge.transport.server import AuthThrottle, HostServer

KEY = bytes(range(32))
KEYS = {"pad-01": KEY, "pad-02": bytes(32)}


class FakeTablet:
    device_id = None

    def __init__(self, port, key_id="pad-01", key=KEY):
        self.port, self.key_id, self.key = port, key_id, key
        self.decoder = FrameDecoder()
        self.pending = []

    async def open(self):
        self.reader, self.writer = await asyncio.open_connection("127.0.0.1", self.port)

    async def send(self, message):
        self.writer.write(encode_frame(encode_message(message)))
        await self.writer.drain()

    async def send_raw(self, data):
        self.writer.write(data)
        await self.writer.drain()

    async def recv(self, timeout=3.0):
        while not self.pending:
            chunk = await asyncio.wait_for(self.reader.read(65536), timeout)
            if not chunk:
                raise ConnectionResetError
            # Video chunks are not JSON; tests that need them read the socket directly.
            self.pending += [f for f in self.decoder.feed(chunk) if f.channel != Channel.VIDEO]
        return decode_message(self.pending.pop(0))

    async def recv_until(self, msg_type, timeout=3.0):
        while True:
            message = await self.recv(timeout)
            if message["type"] == msg_type:
                return message

    async def connect(self):
        await self.open()
        hs = ClientHandshake(
            self.key_id, self.key, capabilities=["video.h264", "input.touch"],
            app_version="test", model="test", android_sdk=34, device_id=self.device_id,
        )  # fmt: skip
        self.challenge = await self.recv()
        await self.send(hs.receive_challenge(self.challenge))
        reply = await self.recv()
        return hs.receive_welcome(reply)

    async def closed(self, timeout=3.0):
        with contextlib.suppress(ProtocolError):
            while True:
                if not await asyncio.wait_for(self.reader.read(65536), timeout):
                    return True

    def close(self):
        self.writer.close()


@pytest.fixture
async def server():
    srv = HostServer(KEYS.get, port=0, heartbeat_ms=100, handshake_timeout=0.5)
    await srv.start()
    yield srv
    await srv.close()


async def until(predicate, timeout=2.0):
    for _ in range(int(timeout / 0.01)):
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition not reached")


async def test_authenticated_session_then_bye(server):
    tablet = FakeTablet(server.port)
    session = await tablet.connect()
    assert session.capabilities == {"video.h264", "input.touch"}
    await until(lambda: server.active is not None)
    await tablet.send({"type": "bye", "reason": "user"})
    assert await tablet.closed()
    await until(lambda: server.active is None)


async def test_ping_gets_pong_and_host_sends_heartbeats(server):
    tablet = FakeTablet(server.port)
    await tablet.connect()
    await tablet.send({"type": "ping", "t_us": 42})
    pong = await tablet.recv_until("pong")
    assert pong["echo_t_us"] == 42
    assert (await tablet.recv_until("ping"))["t_us"] > 0
    tablet.close()


async def test_silent_client_times_out(server):
    tablet = FakeTablet(server.port)
    await tablet.connect()
    await until(lambda: server.active is not None)
    # Do not answer; 5 x 100 ms heartbeats later the host drops the session.
    await until(lambda: server.active is None, timeout=3)


async def test_wrong_key_gets_auth_failed(server):
    tablet = FakeTablet(server.port, key=b"\x09" * 32)
    with pytest.raises(ProtocolError) as info:
        await tablet.connect()
    assert info.value.code == "auth_failed"
    assert await tablet.closed()


async def test_handshake_timeout_closes_connection(server):
    tablet = FakeTablet(server.port)
    await tablet.open()
    assert (await tablet.recv())["type"] == "challenge"
    assert await tablet.closed(timeout=3)


async def test_malformed_frame_is_fatal(server):
    tablet = FakeTablet(server.port)
    await tablet.open()
    await tablet.recv()
    await tablet.send_raw(b"XX" + bytes(10))
    error = await tablet.recv()
    assert (error["code"], error["fatal"]) == ("malformed_frame", True)
    assert await tablet.closed()


async def test_non_fatal_error_keeps_session(server):
    tablet = FakeTablet(server.port)
    await tablet.connect()
    payload = b'{"type":"nope"}'
    header = encode_frame(encode_message({"type": "ping", "t_us": 1}))[:8]
    bogus = header + len(payload).to_bytes(4, "big") + payload
    await tablet.send_raw(bogus)
    assert (await tablet.recv_until("error"))["code"] == "unknown_type"
    await tablet.send({"type": "ping", "t_us": 7})
    assert (await tablet.recv_until("pong"))["echo_t_us"] == 7
    tablet.close()


async def test_second_tablet_is_busy(server):
    first = FakeTablet(server.port)
    await first.connect()
    second = FakeTablet(server.port, key_id="pad-02", key=bytes(32))
    with pytest.raises(ProtocolError) as info:
        await second.connect()
    assert info.value.code == "busy"
    assert server.active is not None and server.active.session.key_id == "pad-01"
    first.close()


async def test_same_tablet_reconnect_replaces_stale_session(server):
    old = FakeTablet(server.port)
    await old.connect()
    new = FakeTablet(server.port)
    await new.connect()
    assert (await old.recv_until("bye"))["reason"] == "restart"
    assert await old.closed()
    assert server.active is not None
    assert server.sessions_started == 2
    new.close()


async def test_shutdown_sends_bye(server):
    tablet = FakeTablet(server.port)
    await tablet.connect()
    await server.close()
    assert (await tablet.recv_until("bye"))["reason"] == "shutdown"


async def test_throttle_locks_out_after_failures(server):
    clock = [0.0]
    server.throttle = AuthThrottle(max_failures=2, window=60, lockout=60, clock=lambda: clock[0])
    for _ in range(2):
        with pytest.raises(ProtocolError, match="auth_failed"):
            await FakeTablet(server.port, key=b"\x01" * 32).connect()
    with pytest.raises(ProtocolError, match="auth_failed"):  # correct key, but locked out
        await FakeTablet(server.port).connect()
    clock[0] = 61
    assert (await FakeTablet(server.port).connect()).key_id == "pad-01"


def test_throttle_window_forgets_old_failures():
    clock = [0.0]
    throttle = AuthThrottle(max_failures=3, window=10, lockout=5, clock=lambda: clock[0])
    for t in (0, 1, 12, 12.5):  # 0 and 1 fall out of the 10 s window
        clock[0] = t
        throttle.record_failure()
    assert not throttle.blocked()
    clock[0] = 13
    throttle.record_failure()  # 12, 12.5, 13 -> third failure in window
    assert throttle.blocked()
    clock[0] = 18.5
    assert not throttle.blocked()


async def test_busy_port_falls_back_to_ephemeral(server):
    other = HostServer(KEYS.get, port=server.port)
    port = await other.start()
    assert port not in (0, server.port)
    await other.close()


def test_single_instance_lock(tmp_path):
    from padbridge.app import AlreadyRunning, single_instance

    lock = tmp_path / "host.lock"
    with single_instance(lock), pytest.raises(AlreadyRunning), single_instance(lock):
        pass
    with single_instance(lock):  # released after exit
        pass


async def test_status_sent_after_welcome_and_on_change(linux_encoders):
    from padbridge.diagnostics.status import Component, initial_components

    changes = []
    comps = initial_components("auto", {"vah264enc": True})
    srv = HostServer(KEYS.get, port=0, components=comps, on_change=lambda: changes.append(1))
    await srv.start()
    try:
        tablet = FakeTablet(srv.port)
        await tablet.connect()
        first = await tablet.recv_until("status")
        assert first["components"]["encoder"]["name"] == "vah264enc"
        await srv.set_component("display", Component("ok", "virtual monitor EXT-1"))
        second = await tablet.recv_until("status")
        assert second["components"]["display"] == {"state": "ok", "detail": "virtual monitor EXT-1"}
        await srv.set_component("display", Component("ok", "virtual monitor EXT-1"))  # no-op
        assert changes  # session start and component change both notify
        tablet.close()
    finally:
        await srv.close()


async def test_pong_updates_rtt_and_session_description(server):
    tablet = FakeTablet(server.port)
    await tablet.connect()
    ping = await tablet.recv_until("ping")
    await tablet.send({"type": "pong", "t_us": 1, "echo_t_us": ping["t_us"]})
    await until(lambda: server.active is not None and server.active.rtt_ms is not None)
    info = server.active.describe()
    client = {"app_version": "test", "model": "test", "android_sdk": 34}
    assert info["client"] == client | {"name": "test", "id": None}
    assert info["rtt_ms"] >= 0 and info["key_id"] == "pad-01"
    tablet.close()


async def test_geometry_starts_stream_config_and_gop_replay():
    from padbridge.capture.feed import VideoFeed
    from padbridge.capture.pipeline import EncodedUnit
    from padbridge.protocol.framing import Channel
    from padbridge.protocol.video import Reassembler

    feed = VideoFeed(asyncio.get_running_loop())
    feed.push(EncodedUnit(b"\x00\x00\x00\x01\x65" + b"k" * 70_000, 1, True))  # key, 2 chunks
    feed.push(EncodedUnit(b"\x00\x00\x00\x01\x41delta", 2, False))
    info = {"codec": "h264", "width": 1280, "height": 720, "fps": 30, "encoder": "x264enc"}
    srv = HostServer(KEYS.get, port=0, video=feed, stream_info=lambda: info)
    await srv.start()
    try:
        tablet = FakeTablet(srv.port)
        await tablet.connect()
        geometry = {"type": "geometry", "epoch": 1, "surface": {"w": 2408, "h": 1720},
                    "content_rect": {"x": 0, "y": 183, "w": 2408, "h": 1354},
                    "device_rotation": 90, "video_rotation": 0,
                    "insets": {"left": 0, "top": 0, "right": 0, "bottom": 0},
                    "density_dpi": 360}  # fmt: skip
        await tablet.send(geometry)
        ack = await tablet.recv_until("geometry_ack")
        assert ack["epoch"] == 1 and ack["monitor"]["logical_width"] == 1280
        config = await tablet.recv_until("stream_config")
        assert (config["stream_epoch"], config["width"], config["encoder"]) == (1, 1280, "x264enc")

        reasm, units = Reassembler(), []
        while len(units) < 2:
            chunk = await asyncio.wait_for(tablet.reader.read(65536), 3)
            for frame in tablet.decoder.feed(chunk):
                if frame.channel is Channel.VIDEO:
                    au = reasm.push(frame)
                    if au:
                        units.append(au)
        assert [u.keyframe for u in units] == [True, False]
        assert units[0].data.endswith(b"k" * 10)
        assert feed.subscribed
        await tablet.send({"type": "bye", "reason": "user"})
        await until(lambda: not feed.subscribed)
    finally:
        await srv.close()


async def test_bad_geometry_is_a_non_fatal_error(server):
    tablet = FakeTablet(server.port)
    await tablet.connect()
    await tablet.send({"type": "geometry", "epoch": "one"})
    err = await tablet.recv_until("error")
    assert (err["code"], err["fatal"]) == ("invalid_message", False)
    await tablet.send({"type": "ping", "t_us": 3})
    assert (await tablet.recv_until("pong"))["echo_t_us"] == 3
    tablet.close()


async def test_keyframe_requests_are_rate_limited():
    from padbridge.capture.feed import VideoFeed
    from padbridge.capture.pipeline import EncodedUnit

    feed = VideoFeed(asyncio.get_running_loop())
    feed.push(EncodedUnit(b"\x00\x00\x00\x01\x65key", 1, True))
    info = {"codec": "h264", "width": 1280, "height": 720, "fps": 30, "encoder": "x264enc"}
    srv = HostServer(KEYS.get, port=0, video=feed, stream_info=lambda: info)
    await srv.start()
    try:
        tablet = FakeTablet(srv.port)
        await tablet.connect()
        await tablet.send({"type": "geometry", "epoch": 1, "surface": {"w": 1, "h": 1},
                           "content_rect": {"x": 0, "y": 0, "w": 1, "h": 1}})  # fmt: skip
        await tablet.recv_until("stream_config")
        forced = []
        feed.force_keyframe = lambda: forced.append(1)
        for _ in range(10):
            await tablet.send({"type": "keyframe_request", "stream_epoch": 1})
        await tablet.send({"type": "ping", "t_us": 1})
        await tablet.recv_until("pong")
        assert forced == [1]  # 10 requests within 250 ms -> one forced keyframe
        assert feed.skip_until_key  # nothing more is sent until that keyframe
        tablet.close()
    finally:
        await srv.close()


GEOMETRY = {"type": "geometry", "epoch": 1, "surface": {"w": 2408, "h": 1720},
            "content_rect": {"x": 0, "y": 183, "w": 2408, "h": 1354}}  # fmt: skip


def touch_msg(seq, epoch, action, x=0.5, y=0.5):
    return {"type": "touch", "seq": seq, "t_us": seq, "epoch": epoch,
            "contacts": [{"id": 0, "action": action, "x": x, "y": y}]}  # fmt: skip


async def touch_server(backend):
    from padbridge.input.touch import TouchInjector

    injector = TouchInjector(backend, 1280, 720)
    srv = HostServer(KEYS.get, port=0, touch=lambda: injector)
    await srv.start()
    return srv, injector


async def test_touch_is_injected_and_acknowledged():
    from tests.host.test_touch import FakeBackend

    backend = FakeBackend()
    srv, _ = await touch_server(backend)
    try:
        tablet = FakeTablet(srv.port)
        await tablet.connect()
        await tablet.send(touch_msg(1, 1, "down"))
        assert (await tablet.recv_until("input_ack"))["status"] == "not_ready"  # no geometry yet
        await tablet.send(GEOMETRY)
        await tablet.recv_until("geometry_ack")
        await tablet.send(touch_msg(2, 1, "down", 0.25, 0.75))
        ack = await tablet.recv_until("input_ack")
        assert (ack["up_to_seq"], ack["status"], ack["dropped"]) == (2, "accepted", 1)
        assert ack["host_latency_us"] >= 0
        await tablet.send(touch_msg(3, 99, "up"))
        assert (await tablet.recv_until("input_ack"))["status"] == "stale_geometry"
        assert backend.calls == [("down", 0, 320.0, 540.0)]
        tablet.close()  # disconnect with the finger still down
        await until(lambda: ("up", 0) in backend.calls)
    finally:
        await srv.close()


async def test_touch_needs_capability_and_reports_backend_failure():
    from padbridge.protocol.handshake import ClientHandshake

    from tests.host.test_touch import FakeBackend

    srv, _ = await touch_server(FakeBackend(fail=True))
    try:
        tablet = FakeTablet(srv.port)
        await tablet.connect()
        await tablet.send(GEOMETRY)
        await tablet.recv_until("geometry_ack")
        await tablet.send(touch_msg(1, 1, "down"))
        assert (await tablet.recv_until("input_ack"))["status"] == "unavailable"
        tablet.close()

        no_touch = FakeTablet(srv.port)
        await no_touch.open()
        hs = ClientHandshake("pad-01", KEY, capabilities=["video.h264"], app_version="t",
                             model="t", android_sdk=34)  # fmt: skip
        await no_touch.send(hs.receive_challenge(await no_touch.recv()))
        hs.receive_welcome(await no_touch.recv_until("welcome"))
        await no_touch.send(touch_msg(1, 1, "down"))
        err = await no_touch.recv_until("error")
        assert (err["code"], err["fatal"]) == ("capability_missing", False)
        no_touch.close()
    finally:
        await srv.close()


async def test_restart_stream_sends_new_stream_config_to_streaming_client():
    from padbridge.capture.feed import VideoFeed
    from padbridge.capture.pipeline import EncodedUnit

    feed = VideoFeed(asyncio.get_running_loop())
    feed.push(EncodedUnit(b"\x00\x00\x00\x01\x65key", 1, True))
    info = {"codec": "h264", "width": 1280, "height": 720, "fps": 30, "encoder": "x264enc"}
    srv = HostServer(KEYS.get, port=0, video=feed, stream_info=lambda: info)
    await srv.start()
    try:
        tablet = FakeTablet(srv.port)
        await tablet.connect()
        await srv.restart_stream(info)  # no video client yet: nothing sent, no error
        await tablet.send(GEOMETRY)
        assert (await tablet.recv_until("stream_config"))["stream_epoch"] == 1
        feed.new_stream()
        await srv.restart_stream(info)
        assert (await tablet.recv_until("stream_config"))["stream_epoch"] == 2
        tablet.close()
    finally:
        await srv.close()


async def test_audio_reaches_only_a_client_that_asked_for_it():
    srv = HostServer(KEYS.get, port=0, heartbeat_ms=100)
    await srv.start()
    try:
        plain = FakeTablet(srv.port)
        await plain.connect()
        await until(lambda: srv.active is not None)
        assert not srv.wants_audio
        srv.push_audio(b"\x01" * 16)
        plain.close()
        await until(lambda: srv.active is None)

        listener = FakeTablet(srv.port)
        await listener.open()
        hs = ClientHandshake(
            "pad-01", KEY, capabilities=["video.h264", "audio.output"],
            app_version="t", model="t", android_sdk=34,
        )  # fmt: skip
        await listener.send(hs.receive_challenge(await listener.recv()))
        assert "audio.output" in hs.receive_welcome(await listener.recv()).capabilities
        await until(lambda: srv.wants_audio)
        srv.push_audio(b"\x02" * 16)
        decoder, audio = FrameDecoder(), []
        while not audio:
            chunk = await asyncio.wait_for(listener.reader.read(65536), 3)
            audio += [f.payload for f in decoder.feed(chunk) if f.channel is Channel.AUDIO]
        assert audio == [b"\x02" * 16]
        listener.close()
    finally:
        await srv.close()


class FakeVolume:
    available = True

    def __init__(self):
        from padbridge.volume import VolumeState

        self.state = VolumeState(0.3, False, "Test speakers")
        self.applied = []

    async def read(self):
        return self.state

    async def apply(self, level, muted):
        self.applied.append((level, muted))
        self.state = type(self.state)(
            self.state.level if level is None else level,
            self.state.muted if muted is None else muted,
            self.state.device,
        )
        return self.state


async def volume_tablet(port):
    tablet = FakeTablet(port)
    await tablet.open()
    hs = ClientHandshake(
        "pad-01", KEY, capabilities=["video.h264", "control.volume"],
        app_version="t", model="t", android_sdk=34,
    )  # fmt: skip
    await tablet.send(hs.receive_challenge(await tablet.recv()))
    return tablet, hs.receive_welcome(await tablet.recv())


async def test_tablet_controls_pc_volume():
    volume = FakeVolume()
    srv = HostServer(KEYS.get, port=0, volume=volume)  # this tablet answers no heartbeat
    await srv.start()
    try:
        tablet, session = await volume_tablet(srv.port)
        assert "control.volume" in session.capabilities
        first = await tablet.recv_until("volume_state")
        assert first == {"type": "volume_state", "level": 0.3, "muted": False,
                         "device": "Test speakers"}  # fmt: skip
        await tablet.send({"type": "volume", "level": 7})  # clamped, never amplified
        assert (await tablet.recv_until("volume_state"))["level"] == 1.0
        await tablet.send({"type": "volume", "muted": True})
        assert (await tablet.recv_until("volume_state"))["muted"] is True
        assert volume.applied == [(1.0, None), (None, True)]
        # A change made on the PC reaches the tablet without asking.
        volume.state = type(volume.state)(0.6, False, "Test speakers")
        assert (await tablet.recv_until("volume_state"))["level"] == 0.6
        await tablet.send({"type": "volume"})
        assert (await tablet.recv_until("error"))["code"] == "invalid_message"
        await tablet.send({"type": "volume", "muted": "yes"})
        assert (await tablet.recv_until("error"))["code"] == "invalid_message"
        tablet.close()
    finally:
        await srv.close()


async def test_volume_needs_the_capability():
    volume = FakeVolume()
    srv = HostServer(KEYS.get, port=0, heartbeat_ms=100, volume=volume)
    await srv.start()
    try:
        tablet = FakeTablet(srv.port)  # does not ask for control.volume
        await tablet.connect()
        await tablet.send({"type": "volume", "level": 0.5})
        assert (await tablet.recv_until("error"))["code"] == "capability_missing"
        assert volume.applied == []
        tablet.close()
    finally:
        await srv.close()


async def test_volume_not_granted_without_a_backend():
    srv = HostServer(KEYS.get, port=0, heartbeat_ms=100)
    await srv.start()
    try:
        tablet, session = await volume_tablet(srv.port)
        assert "control.volume" not in session.capabilities
        tablet.close()
    finally:
        await srv.close()
