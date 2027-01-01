"""Host runtime: server + ADB reverse supervision until SIGINT/SIGTERM."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from padbridge import PROTOCOL_MAJOR, PROTOCOL_MINOR, __version__, camera, platform
from padbridge.backends import (
    Announcer,
    Ask,
    AudioOutput,
    LayoutMemory,
    SoundOutputs,
    SystemVolume,
    TextFinder,
    TouchInjector,
    desktop_warning,
    physical_outputs,
    play_command,
    prepare_process,
    touch_detail,
)
from padbridge.camera_hub import CameraHub, users, window_is_on
from padbridge.capture.feed import VideoFeed
from padbridge.capture.service import VideoService
from padbridge.config import Config
from padbridge.control import ControlServer
from padbridge.diagnostics.status import Component, StatusFile, initial_components
from padbridge.encode.probe import choose_encoder, probe_encoders
from padbridge.input.text_focus import Rect
from padbridge.known_devices import KnownDevice, KnownDevices
from padbridge.mirror.relay import MirrorChoice, MirrorRelay
from padbridge.pairing import KeyStore, default_state_dir
from padbridge.platform import try_lock
from padbridge.second_screen import server_jar
from padbridge.second_screen.session import SecondScreen, TabletSound
from padbridge.transport.adb import Adb, AdbError
from padbridge.transport.adb_wifi import WifiAdb
from padbridge.transport.discovery import host_id, host_name
from padbridge.transport.identity import load_or_create
from padbridge.transport.lan import LanListener, WirelessSwitch
from padbridge.transport.pairing_desk import PairingDesk
from padbridge.transport.server import HostServer

log = logging.getLogger("padbridge.app")

ADB_POLL_SECONDS = 2.0
CONNECT_SECONDS = 30.0  # to follow a request to connect, perhaps after asking its user
RECOVERY_BACKOFF = (2.0, 5.0, 10.0)
UNPLUG_GRACE = 10.0  # replug recovers in ~6 s; keep the monitor through it
WAITING_FOR_TABLET = "waiting for a device (over USB, or wirelessly if turned on)"
TABLET_ACTIVITY = "local.padbridge.client.MainActivity"
MIRRORING = "paused while the tablet mirrors its screen to a PC display"


class ReverseSupervisor:
    """Keeps `adb reverse tcp:<device_port> tcp:<host_port>` in place.

    adb drops reverse rules when the cable is unplugged, so the rule is re-added
    whenever the tablet comes back. Only PadBridge's own rule is ever touched.
    """

    def __init__(self, adb: Adb, device_port: int, host_port: int) -> None:
        self.adb = adb
        self.device_port = device_port
        self.host_port = host_port
        self.state = "unknown"
        self.detail = ""

    def check(self) -> str:
        try:
            if self.adb.serial is None or self.state != "ready":
                self.adb.select_device()
            if not self.adb.has_reverse(self.device_port, self.host_port):
                self.adb.reverse(self.device_port, self.host_port)
            state, detail = "ready", ""
        except AdbError as exc:
            state, detail = "waiting", str(exc)
        if state != self.state:
            fields = {"device_port": self.device_port, "host_port": self.host_port}
            if detail:
                fields["detail"] = detail
            log.info(f"adb reverse {state}", extra={"fields": fields})
            self.state = state
        self.detail = detail
        return state

    def remove(self) -> None:
        if self.adb.serial:
            self.adb.remove_reverse(self.device_port)


class AlreadyRunning(RuntimeError):
    pass


@contextlib.contextmanager
def single_instance(lock_path: Path | None = None) -> Iterator[None]:
    """Hold an exclusive lock so two hosts never fight over the same adb reverse rule."""
    lock_path = lock_path or default_state_dir() / "host.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        for attempts_left in (2, 1, 0):  # host_running takes the lock for a moment
            if try_lock(fd):
                break
            if not attempts_left:
                raise AlreadyRunning("another PadBridge host is already running")
            time.sleep(0.05)
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
        yield
    finally:
        os.close(fd)  # releases the lock


def default_layout_path() -> Path:
    return default_state_dir() / "layout.json"


def default_mirror_choice_path() -> Path:
    return default_state_dir() / "mirror.json"


def default_status_path() -> Path:
    return default_state_dir() / "status.json"


def build_snapshot(
    server: HostServer,
    supervisor: ReverseSupervisor | None,
    lan: LanListener,
    devices: list[KnownDevice],
    config: Config,
) -> dict[str, Any]:
    active = server.active
    return {
        "version": __version__,
        "protocol": f"{PROTOCOL_MAJOR}.{PROTOCOL_MINOR}",
        "pid": os.getpid(),
        "updated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "settings": config.window_settings(),
        "paired_tablets": len(devices),
        "devices": [d.to_dict() for d in devices],
        "transport": {
            "state": supervisor.state if supervisor else "disabled",
            "detail": supervisor.detail if supervisor else "adb management disabled (--no-adb)",
            "device_port": supervisor.device_port if supervisor else None,
            "host_port": server.port,
        },
        "wireless": lan.describe(),
        "session": active.describe() if active and active.session else None,
        "components": {k: c.to_wire() for k, c in server.components.items()},
        "mirror": server.mirror.describe() if server.mirror else None,
        "camera": server.camera.describe() if server.camera else None,
    }


async def open_in_browser(url: str) -> None:
    """Open an https link in the user's default browser, without a shell."""
    if platform.WINDOWS:
        with contextlib.suppress(OSError):
            await asyncio.to_thread(os.startfile, url)
        return
    try:
        proc = await asyncio.create_subprocess_exec(
            "xdg-open", url, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
        )
    except OSError as exc:
        log.warning("could not open the link", extra={"fields": {"detail": str(exc)}})
        return
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(proc.wait(), 10)


async def run_host(
    config: Config,
    *,
    keystore: KeyStore | None = None,
    use_adb: bool = True,
    use_display: bool = True,
    status_file: StatusFile | None = None,
) -> int:
    prepare_process()
    keystore = keystore or KeyStore()
    status_file = status_file or StatusFile(default_status_path())
    if not keystore.key_ids():
        log.warning("no paired tablets; run `padbridge pair` first")
    # Install signal handlers before listening so an early SIGTERM still cleans up.
    stop = asyncio.Event()
    wake = asyncio.Event()  # poll now: stopping, or a device came or went
    loop = asyncio.get_running_loop()

    def request_stop() -> None:
        stop.set()
        wake.set()

    forget_signals = platform.on_stop_signal(loop, request_stop)
    probed = await asyncio.to_thread(probe_encoders)
    components = initial_components(config.video.encoder, probed)
    log.info(
        "encoder probe",
        extra={"fields": {name: ok for name, ok in probed.items()} | {
            "selected": components["encoder"].name or "none"}},
    )  # fmt: skip
    dirty = asyncio.Event()

    def force_keyframe() -> None:
        pipeline = video.pipeline if video is not None else None
        if pipeline is not None and hasattr(pipeline, "force_keyframe"):
            pipeline.force_keyframe()

    feed = VideoFeed(asyncio.get_running_loop(), force_keyframe=force_keyframe)
    video: VideoService | None = None
    touch: TouchInjector | None = None

    def stream_params() -> dict[str, Any]:
        assert video is not None
        return {"codec": "h264", "width": video.width, "height": video.height,
                "fps": video.fps, "encoder": video.encoder}  # fmt: skip

    def stream_info() -> dict[str, Any] | None:
        """Stream parameters for stream_config, or None while no video is running."""
        if video is None or video.pipeline is None or not use_display:
            return None
        return stream_params()

    known = KnownDevices()
    present: tuple[str, str, str | None] | None = None  # the connected device's key, name, ID

    def note_seen(key_id: str, name: str, device_id: str | None) -> None:
        known.seen(key_id, name, device_id, paired=keystore.key_ids())

    def on_change() -> None:
        nonlocal present
        dirty.set()
        active = server.active
        session = active.session if active is not None else None
        now = None
        if active is not None and session is not None:
            now = (session.key_id, active.client.get("name", ""), active.client.get("id"))
        if now != present:
            for device in {d for d in (present, now) if d is not None}:
                note_seen(*device)  # both when it comes and when it goes
            if (now is None) != (present is None):
                wake.set()
            present = now

    def monitor_area() -> Rect | None:
        place = video.area() if video is not None else None
        return Rect(*place) if place is not None else None

    relay = MirrorRelay() if use_display else None
    linux = sys.platform == "linux"

    def camera_app_on_tablet() -> bool | None:
        device = camera.devices().get("auto")
        connector = video.connector() if video is not None else None
        if device is None or connector is None:
            return None
        return window_is_on(connector, users(device))

    webcam = CameraHub(on_tablet=camera_app_on_tablet) if linux else None
    supervisor_ref: list[ReverseSupervisor | None] = [None]

    wifi_adb = WifiAdb()

    async def tablet_adb() -> Adb:
        """For the device of this session only: by its address on Wi-Fi, else the cable."""
        active = server.active
        if active is not None and active.lan:
            return await asyncio.to_thread(wifi_adb.open, active.address)
        supervisor = supervisor_ref[0]
        if supervisor is None or supervisor.state != "ready":
            raise AdbError("the device is not connected over adb")
        return supervisor.adb

    try:
        own_id: str | None = host_id((await asyncio.to_thread(load_or_create)).fingerprint)
    except (OSError, ValueError) as exc:  # wireless will not work either, and says so itself
        log.warning("no host identity", extra={"fields": {"detail": str(exc)}})
        own_id = None

    def fingerprint() -> bytes | None:
        return lan.identity.fingerprint if lan.identity is not None else None

    name = host_name(config.name)
    desk = PairingDesk(keystore, fingerprint, name, on_paired=note_seen)
    server = HostServer(
        keystore.get,
        bind_host=config.bind_host,
        port=config.port,
        host_version=__version__,
        components=components,
        on_change=on_change,
        video=feed,
        stream_info=stream_info,
        bitrate_kbps=config.video.bitrate_kbps,
        set_bitrate=lambda kbps: video.set_bitrate(kbps) if video is not None else None,
        touch=lambda: touch,
        text_finder=TextFinder if use_display else None,
        monitor_area=monitor_area,
        volume=SystemVolume(),
        mirror=relay,
        camera=webcam,
        camera_problem=camera.problem,
        mirror_choice=MirrorChoice(default_mirror_choice_path()),
        sound=SoundOutputs(),
        open_url=open_in_browser,
        second_screen=(
            SecondScreen(
                relay,
                tablet_adb,
                server_jar.verified,
                launcher_package=lambda: config.android_package,
            )
            if relay
            else None
        ),
        tablet_sound=TabletSound(tablet_adb, server_jar.verified, player=play_command)
        if use_adb
        else None,
        pairing=desk,
        host_id=lambda: own_id,
        host_name=name,
    )
    try:
        await server.start()
        if webcam is not None:
            webcam.open()
    except OSError:
        forget_signals()
        raise
    v = config.video
    video = VideoService(
        v.source, choose_encoder(v.encoder, probed), v.width, v.height, v.fps, v.bitrate_kbps,
        on_unit=feed.submit,
        desktop_warning=desktop_warning,
        layout=LayoutMemory(default_layout_path()),
        cursor_mode={"hidden": 0, "embedded": 1, "metadata": 2}[v.cursor],
    )  # fmt: skip
    video.feed_overflows = lambda: feed.stats.overflows  # catch-ups in the status
    supervisor = (
        ReverseSupervisor(Adb(serial=config.adb_serial), config.port, server.port)
        if use_adb
        else None
    )
    supervisor_ref[0] = supervisor
    lan = LanListener(
        server, config.wireless_port, config.wireless_interface, announcer=Announcer(name)
    )
    wireless = WirelessSwitch()

    async def wireless_ready() -> str:
        """For pairing: "" once devices can connect, else why not."""
        if not wireless.on:
            return "wireless is off"
        for _ in range(20):  # it may have been switched on a moment ago
            if lan.state in ("ready", "failed"):
                break
            wake.set()
            await asyncio.sleep(0.25)
        return "" if lan.state == "ready" else lan.detail or "wireless is still starting"

    asker = Ask(name)

    async def stop_asking() -> None:
        await asyncio.to_thread(asker.withdraw)

    async def connect_device(device_id: str) -> str:
        """The device always makes the connection, so all the PC can do is ask."""
        problem = await wireless_ready() or await lan.ask(asker, device_id, "connect")
        if problem:
            return problem
        try:
            async with asyncio.timeout(CONNECT_SECONDS):
                while server.active is None or server.active.client.get("id") != device_id:
                    await asyncio.sleep(0.1)
        except TimeoutError:
            return (
                "the device did not answer; open PadBridge on it, and if it uses another PC, "
                "choose this one there under Devices"
            )
        finally:
            await stop_asking()
        return ""

    async def disconnect_device(key_id: str) -> str:
        return "" if await server.disconnect(key_id) else "it is not connected"

    async def forget_device(key_id: str) -> str:
        if not keystore.remove(key_id):  # first, so that it cannot come back in between
            return "it is not paired"
        await server.disconnect(key_id)
        dirty.set()
        return ""

    async def stop_host(_device: str) -> str:
        loop.call_later(0.1, request_stop)  # after the answer
        return ""

    control = ControlServer(
        desk,
        wireless_ready,
        commands={
            "connect": connect_device,
            "disconnect": disconnect_device,
            "forget": forget_device,
            "stop": stop_host,
        },
        ask=lambda device_id: lan.ask(asker, device_id, "pair"),
        asked=stop_asking,
    )
    publisher: asyncio.Task[None] | None = None
    audio = AudioOutput(server.push_audio)
    try:
        # Everything after the server starts runs inside try so `finally` always
        # removes the virtual monitor, the status file, and the adb reverse rule.
        await control.start()

        async def publish() -> None:
            while not stop.is_set():
                dirty.clear()
                devices = known.list(keystore.key_ids())
                status_file.write(build_snapshot(server, supervisor, lan, devices, config))
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(dirty.wait(), ADB_POLL_SECONDS)

        publisher = asyncio.create_task(publish())
        retry_at = 0.0
        backoff = iter(RECOVERY_BACKOFF)

        async def start_video(restart: bool) -> bool:
            """(Re)start the video source and touch backend; True when everything is up."""
            nonlocal touch
            if touch is not None:
                touch.release_all()
                touch = None
            await server.set_component(
                "display", Component("starting", f"starting {v.source} source")
            )
            # New epoch and stream_config first, so the new pipeline's first keyframe
            # already carries the epoch a streaming tablet expects.
            feed.new_stream()
            await server.restart_stream(stream_params())
            started = await asyncio.to_thread(video.restart)
            for key, component in started.items():
                await server.set_component(key, component)
            backend = video.input_backend
            if backend is not None:
                touch = TouchInjector(backend, v.width, v.height)
                touch.scale = video.input_scale
                try:
                    await asyncio.to_thread(touch.prime)
                except Exception as exc:  # only costs the first tap
                    log.warning("touch priming failed", extra={"fields": {"detail": str(exc)}})
                await server.set_component("input", Component("ok", touch_detail))
            else:
                await server.set_component(
                    "input", Component("unavailable", "no virtual monitor to send input to")
                )
            failed = [c.detail for c in started.values() if c.state == "failed"]
            if failed:
                log.warning("video unavailable", extra={"fields": {"detail": failed[0]}})
                return False
            # A tablet that connected while video was stopped is waiting with its geometry.
            await server.restart_stream(stream_params(), start_waiting=True)
            fields = {"source": v.source, "encoder": video.encoder, "restart": restart}
            log.info("video started", extra={"fields": fields})
            return True

        async def stop_video(reason: str) -> None:
            nonlocal touch
            if touch is not None:
                touch.release_all()
                touch = None
            await asyncio.to_thread(video.close)
            feed.new_stream()
            for key in ("display", "capture", "encoder", "input"):
                await server.set_component(key, Component("unavailable", reason))
            log.info("video stopped", extra={"fields": {"reason": reason}})

        async def launch_tablet_app() -> None:
            assert supervisor is not None
            component = f"{config.android_package}/{TABLET_ACTIVITY}"
            try:
                await asyncio.to_thread(supervisor.adb.start_activity, component)
                log.info("tablet app opened", extra={"fields": {"component": component}})
            except AdbError as exc:
                log.warning("could not open the tablet app", extra={"fields": {"detail": str(exc)}})

        audio_unwanted_since: float | None = None
        video_on = False  # video wanted and started (possibly retrying after a failure)
        absent_since: float | None = None
        tablet_was_ready = False
        if not use_display:
            await server.set_component(
                "display", Component("unavailable", "video disabled (--no-display)")
            )
        elif supervisor is not None:
            for key in ("display", "capture", "encoder", "input"):
                await server.set_component(key, Component("unavailable", WAITING_FOR_TABLET))
        while not stop.is_set():
            wake.clear()
            await lan.update(wireless.on)
            if wifi_adb.is_open and (server.active is None or not server.active.lan):
                await asyncio.to_thread(wifi_adb.close)
            if supervisor:
                await asyncio.to_thread(supervisor.check)
                dirty.set()
                ready = supervisor.state == "ready"
                if ready and not tablet_was_ready and config.launch_tablet_app:
                    await launch_tablet_app()
                tablet_was_ready = ready
            if server.active is not None and server.mirror is not None:
                try:
                    await server.set_displays(await asyncio.to_thread(physical_outputs))
                except Exception as exc:  # GNOME busy reconfiguring: next poll
                    log.debug("display list failed", extra={"fields": {"detail": str(exc)}})
            if server.active is not None and server.sound is not None:
                await server.refresh_sound_outputs()
            # The virtual monitor exists only while a tablet is plugged in or connected
            # (always with --no-adb), so GNOME never keeps an invisible one. While the tablet
            # mirrors its own screen nobody sees the monitor, so it goes at once.
            mirroring = server.mirroring
            wanted = (
                use_display
                and (supervisor is None or supervisor.state == "ready" or server.active is not None)
                and not mirroring
            )
            now = loop.time()
            if mirroring and video_on:
                video_on = False
                await stop_video(MIRRORING)
            if wanted:
                absent_since = None
                if not video_on:
                    video_on = True
                    backoff = iter(RECOVERY_BACKOFF)
                    if not await start_video(restart=False):
                        retry_at = now + next(backoff)
            elif video_on:
                absent_since = absent_since if absent_since is not None else now
                if now - absent_since >= UNPLUG_GRACE:
                    video_on = False
                    await stop_video(WAITING_FOR_TABLET)
            if video_on:
                for key, component in (await asyncio.to_thread(video.check)).items():
                    if component.state == "failed" and server.components.get(key) != component:
                        log.warning("video failed", extra={"fields": {key: component.detail}})
                        retry_at = loop.time() + RECOVERY_BACKOFF[0]
                    await server.set_component(key, component)
                if touch is not None:
                    touch.scale = video.input_scale
                if video.encoder_restart_due:
                    # The monitor, and every window on it, stays. A new encoder restarts its
                    # timestamps, so the tablet gets a new stream epoch before its first unit.
                    feed.new_stream()
                    await server.restart_stream(stream_params())
                    restarted = await asyncio.to_thread(video.restart_encoder)
                    await server.set_component("encoder", restarted)
                if video.failed and touch is not None:
                    touch.release_all()
                    touch = None
                    await server.set_component(
                        "input", Component("unavailable", "virtual monitor lost")
                    )
                if video.failed and loop.time() >= retry_at:
                    log.info("recreating virtual monitor")
                    if await start_video(restart=True):
                        backoff = iter(RECOVERY_BACKOFF)
                    else:
                        retry_at = loop.time() + next(backoff, RECOVERY_BACKOFF[-1])
            # Speakers follow a client that plays audio, with the unplug grace period, so a
            # quick replug does not send the sound to the laptop speakers.
            if server.wants_audio:
                audio_unwanted_since = None
                audio.start()
            elif audio.running:
                audio_unwanted_since = audio_unwanted_since or loop.time()
                if loop.time() - audio_unwanted_since >= UNPLUG_GRACE:
                    await audio.stop()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(wake.wait(), ADB_POLL_SECONDS)
    finally:
        log.info("host stopping")
        if server.second_screen is not None:
            await server.second_screen.stop(None)
        if server.tablet_sound is not None:
            await server.tablet_sound.stop()
        if server.mirror is not None:
            await server.mirror.stop(None)
        await audio.stop()
        if publisher is not None:
            publisher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await publisher
        status_file.remove()
        await asyncio.to_thread(video.close)
        await control.close()
        await stop_asking()
        if supervisor:
            # Before the goodbye: a cable that connects to nobody looks broken to the tablet, which
            # then stays on Wi-Fi for 10 minutes.
            await asyncio.to_thread(supervisor.remove)
        await lan.stop()
        await server.close()
        if webcam is not None:
            await webcam.close()
        await asyncio.to_thread(wifi_adb.close)
        forget_signals()
    return 0
