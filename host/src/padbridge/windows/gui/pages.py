"""The window's pages."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QLineEdit,
    QPlainTextEdit,
    QRadioButton,
    QSlider,
    QWidget,
)

from padbridge import platform
from padbridge.audio_outputs import SoundOutput
from padbridge.control import run_command
from padbridge.gui.choices import QUALITIES, RATES, SIZES, Choice, position, with_current
from padbridge.gui.state import APK, HostState, install_app, run
from padbridge.gui.text import (
    device_subtitle,
    search_hint,
    summary,
    wireless_subtitle,
)
from padbridge.nearby import CONNECTED, NEW, Listed, device_list
from padbridge.search import FINISHED, SEARCHING
from padbridge.transport.discovery import host_name
from padbridge.transport.lan import WirelessSwitch
from padbridge.volume import VolumeState
from padbridge.windows import camera_setup, driver, service, setup
from padbridge.windows.gui import widgets as w
from padbridge.windows.gui.hero import Hero, view
from padbridge.windows.gui.pairing import PairDialog
from padbridge.windows.gui.searching import make_search
from padbridge.windows.gui.work import in_background
from padbridge.windows.sound import SoundOutputs, SystemVolume

if TYPE_CHECKING:
    from padbridge.windows.gui.window import Window


def pair_over_usb() -> str:
    return run(*platform.self_command("pair")).removeprefix("padbridge: ")


def with_wireless(parent: QWidget, window: Window, then: Callable[[], object]) -> None:
    """Turns Wireless on and lets devices through the firewall, then goes on."""
    WirelessSwitch().set(True)
    window.poll()
    if setup.firewall_allowed():
        then()
        return
    text = (
        "Windows Firewall keeps devices on your network away from Konkatter. Windows may ask "
        "for your permission. Only devices that you pair can use this PC."
    )
    if w.ask(parent, "Let devices reach this PC?", text, "Allow", "primary"):
        window.background(setup.allow_firewall, "Devices on your network can connect", then)


class DevicesPage(w.Page):
    def __init__(self, window: Window) -> None:
        super().__init__("Devices")
        self._window = window
        self._state = HostState()
        self._busy: set[str] = set()
        self._shown: list[tuple[str, ...]] | None = None
        self._rows: list[w.Row] = []
        self._search = make_search(self._refresh)
        self._devices: list[Listed] = []
        self._hero = Hero(self._act)
        self.box.addSpacing(8)
        self.box.addWidget(self._hero)
        self._paired, self._nearby = w.Card(), w.Card()
        self._paired_group = self.group("Your devices", self._paired)
        self._spinner = w.Spinner(16)
        self._find = w.button("Search", self._search.start)
        self.group("Nearby", self._nearby, beside=self._spinner, action=self._find)
        self.group("Not listed?", w.Card(
            w.Row("Pair over USB", "Connect the cable. No code is needed",
                  w.button("Pair", self._pair_usb), icon=w.Glyph(w.USB)),
            w.Row("Pair over Wi-Fi", "Choose this PC on the device and compare a code",
                  w.button("Pair", lambda: self._pair(None)), icon=w.Glyph(w.WIFI)),
        ))  # fmt: skip

    def hideEvent(self, _event: Any) -> None:
        self._search.clear()
        self._refresh()

    def end_search(self) -> None:
        self._search.finish()

    def show_state(self, state: HostState) -> None:
        self._state = state
        self._refresh()

    def _act(self, action: str, key_id: str | None) -> None:
        """A button of the large card."""
        device = next((d for d in self._devices if key_id and d.key_id == key_id), None)
        if action == "start":
            self._window.start_stop(True)
        elif action == "pair_usb":
            self._pair_usb()
        elif action == "pair":
            self._pair(None)
        elif device is not None and action == "connect":
            self._connect(device)
        elif device is not None:
            self._run("disconnect", device)

    def _refresh(self) -> None:
        session = (self._state.snapshot or {}).get("session")
        shown = view(self._state)
        self._hero.show_view(shown, busy=shown.device in self._busy)
        self.show_devices(device_list(self._state.known, self._search.found, session))

    def show_devices(self, devices: list[Listed]) -> None:
        self._devices = devices
        searching = self._search.state == SEARCHING
        self._spinner.setVisible(searching)
        self._find.setEnabled(not searching and self._state.wireless)
        self._find.setText("Search again" if self._search.state == FINISHED else "Search")
        hint = search_hint(self._search.error, self._state.wireless, self._search.state)
        shape = [(d.state, d.name, d.key_id or "", d.device_id or "") for d in devices]
        shape.append((*hint, *sorted(self._busy)))
        # New rows only for another list: a click must not get lost over a changed delay.
        if shape != self._shown:
            self._shown = shape
            self._rows = [self._row(d) for d in devices]
            pairs = list(zip(devices, self._rows, strict=True))
            old = [r for d, r in pairs if d.state != NEW]
            new = [r for d, r in pairs if d.state == NEW]
            self._paired.set_rows(old)
            self._paired_group.setVisible(bool(old))  # the large card says what to do without
            self._nearby.set_rows(new or [w.Row(*hint, icon=w.Glyph(w.SEARCH, color="dim"))])
        now = datetime.now().astimezone()
        for device, row in zip(devices, self._rows, strict=True):
            row.set_detail(device_subtitle(device, now))

    def _row(self, device: Listed) -> w.Row:
        actions: list[QWidget] = []
        if (device.key_id or device.device_id) in self._busy:
            actions.append(w.Spinner())
        elif device.can_ask:
            actions.append(w.button("Connect", lambda: self._connect(device)))
        elif device.state == NEW:
            actions.append(w.button("Pair", lambda: self._pair(device), "primary"))
        if device.key_id:
            forget = w.button("", lambda: self._forget(device), "flat")
            forget.setToolTip(f"Forget {device.name}")
            forget.setAccessibleName(f"Forget {device.name}")
            forget.setFixedSize(36, 36)
            glyph = w.Glyph(w.TRASH, 16, "dim", 34)
            glyph.setParent(forget)
            actions.append(forget)
        color = "good" if device.state == CONNECTED else "accent"
        return w.Row(device.name, "", *actions, icon=w.Badge(w.TABLET, 40, color))

    def _connect(self, device: Listed) -> None:
        text = "Connecting from here goes over Wi-Fi. With a cable, connect on the device instead."
        if self._state.wireless or w.ask(self, "Turn on Wireless?", text, "Turn on", "primary"):
            with_wireless(self, self._window, lambda: self._run("connect", device))

    def _run(self, command: str, device: Listed) -> None:
        if command == "connect":
            self.end_search()
        target = device.device_id if command == "connect" else device.key_id
        busy = device.key_id or ""
        self._busy.add(busy)
        self._refresh()
        done = {"connect": "connected", "disconnect": "disconnected", "forget": "forgotten"}

        def finish() -> None:
            self._busy.discard(busy)
            self._refresh()

        self._window.background(
            lambda: run_command(command, target or ""), f"{device.name} {done[command]}", finish
        )

    def _forget(self, device: Listed) -> None:
        text = "It can no longer connect to this PC until you pair it again."
        if w.ask(self, f"Forget {device.name}?", text, "Forget"):
            self._run("forget", device)

    def _pair(self, device: Listed | None) -> None:
        with_wireless(self, self._window, lambda: self._open_pairing(device))

    def _open_pairing(self, device: Listed | None) -> None:
        self.end_search()
        only = (device.device_id, device.name) if device else (None, "")
        dialog = PairDialog(self, self._window.notify_user, *only)
        dialog.start()
        dialog.exec()

    def _pair_usb(self) -> None:
        self.end_search()
        self._window.background(pair_over_usb, "Device paired")


class Setting(w.Choices):
    """A picture setting. Values set by hand are shown too, and never changed unasked."""

    def __init__(self, window: Window, keys: tuple[str, ...], usual: tuple[Choice, ...]) -> None:
        super().__init__(2 if len(usual) % 2 == 0 else 3)
        self._window, self._keys, self._usual = window, keys, usual
        self._values: tuple[Choice, ...] = ()
        self.picked.connect(self._on_picked)

    def show_value(self, value: tuple[int, ...]) -> None:
        self._values = with_current(self._usual, value)
        shown = [(c.label, c.detail) for c in self._values]
        self.show_choices(shown, position(self._values, value))

    def _on_picked(self, index: int) -> None:
        value = self._values[index].value
        self._window.save(dict(zip(self._keys, value, strict=True)))


class DisplayPage(w.Page):
    def __init__(self, window: Window) -> None:
        super().__init__("Display")
        self._driver = DriverRow(window)
        self._driver_group = self.group("One thing is missing", w.Card(self._driver))
        self._size = Setting(window, ("video.width", "video.height"), SIZES)
        self._rate = Setting(window, ("video.fps",), RATES)
        self._quality = Setting(window, ("video.bitrate_kbps",), QUALITIES)
        self._groups = [
            self.group(title, w.Card(setting))
            for title, setting in (
                ("Size", self._size), ("Movement", self._rate), ("Quality", self._quality),
            )
        ]  # fmt: skip

    def show_state(self, state: HostState) -> None:
        self._driver.refresh()
        self._driver_group.setVisible(self._driver.installed is False)
        video = state.config.video
        self._size.show_value((video.width, video.height))
        self._rate.show_value((video.fps,))
        self._quality.show_value((video.bitrate_kbps,))
        for group in self._groups:
            group.setEnabled(not state.config_error)


class DriverRow(w.Row):
    def __init__(self, window: Window) -> None:
        self._button = w.button("Install", self._install, "primary")
        super().__init__("Extra monitor driver", "", self._button, icon=w.Glyph(w.MONITOR_ADD))
        self._window = window
        self.installed: bool | None = None

    def refresh(self) -> None:
        self.installed = setup.driver_installed()
        self._button.setVisible(not self.installed)
        self.set_detail(
            "Installed" if self.installed
            else "Windows needs it to extend the desktop onto a device. "
            "Mirror and Second screen work without it"
        )  # fmt: skip

    def _install(self) -> None:
        text = (
            "Konkatter installs the open source Virtual Display Driver. Windows asks for your "
            "permission, and the screen may flicker for a moment. You can remove the driver "
            "in Settings."
        )
        safe = driver.restore_points_on()
        text += (
            " A restore point is made first." if safe
            else "\n\nSystem Restore is off on this PC, so Windows cannot make a restore point "
            "first. You can turn it on in Windows, or install without one."
        )  # fmt: skip
        answer = "Install" if safe else "Install without"
        if w.ask(self, "Install the extra monitor driver?", text, answer, "primary"):
            self._button.setEnabled(False)
            self._window.background(
                lambda: setup.install_driver(safe), "Extra monitor driver installed",
                lambda: self._button.setEnabled(True),
            )  # fmt: skip


class CameraRow(w.Row):
    """The cameras that other apps on this PC see."""

    def __init__(self, window: Window) -> None:
        self._install = w.button("Install", self._on_install)
        super().__init__("Camera of the device", "", self._install, icon=w.Glyph(w.CAMERA))
        self._remove = w.button("Remove", self._on_remove)
        self.layout().addWidget(self._remove)
        self._window = window

    def refresh(self) -> None:
        there, newest = camera_setup.installed(), camera_setup.up_to_date()
        possible = camera_setup.supported() and camera_setup.DLL.exists()
        self._install.setText("Update" if there else "Install")
        self._install.setVisible(possible and not (there and newest))
        self._remove.setVisible(there)
        if not camera_setup.supported():
            self.set_detail("Needs Windows 11")
        elif there:
            self.set_detail(
                "Apps list it as Konkatter Tablet. Konkatter Camera changes to it while the app's "
                "window is on the device"
            )
        else:
            self.set_detail("Lets meeting apps on this PC use the device's camera")

    def _on_install(self) -> None:
        self._window.background(setup.install_camera, "Camera installed")

    def _on_remove(self) -> None:
        text = "Apps on this PC can no longer use the device's camera."
        if w.ask(self, "Remove the camera?", text, "Remove"):
            self._window.background(setup.remove_camera, "Camera removed")


@dataclass(frozen=True)
class Sound:
    outputs: tuple[SoundOutput, ...] = ()
    default: str | None = None
    volume: VolumeState | None = None
    names: dict[str, str] = field(default_factory=dict)


def read_sound() -> Sound:
    async def read() -> Sound:
        outputs, default = await SoundOutputs().read()
        return Sound(tuple(outputs), default, await SystemVolume().read())

    return asyncio.run(read())


def set_volume(level: float | None, muted: bool | None) -> None:
    asyncio.run(SystemVolume().apply(level, muted))


class SoundPage(w.Page):
    ICONS = {"tablet": w.TABLET, "hdmi": w.SCREEN, "bluetooth": w.BLUETOOTH}  # noqa: RUF012

    def __init__(self, window: Window) -> None:
        super().__init__("Sound")
        self._window = window
        self._outputs: tuple[SoundOutput, ...] | None = None
        self._checks: dict[str, QRadioButton] = {}
        self._changes = 0  # what was read before the last change is out of date
        self._level: float | None = None
        self._setting = False
        self._card = w.Card()
        self.group("Play this PC's sound on", self._card)
        self._slider = QSlider(Qt.Orientation.Horizontal, minimum=0, maximum=100, pageStep=10)
        self._slider.setAccessibleName("Volume")
        self._slider.setMinimumWidth(240)
        self._slider.valueChanged.connect(self._on_volume)
        self._percent = w.label("")
        self._percent.setFixedWidth(44)
        self._mute = w.Switch("Mute")
        self._mute.flipped.connect(self._on_mute)
        self._volume = self.group("Volume", w.Card(
            w.Row("Level", "", self._slider, self._percent, icon=w.Glyph(w.SPEAKER)),
            w.Row("Mute", "", self._mute, icon=w.Glyph(w.MUTE)),
        ))  # fmt: skip
        self._timer = QTimer(self, interval=2000)
        self._timer.timeout.connect(self._read)

    def show_state(self, state: HostState) -> None:
        """Nothing here comes from the host: sound can be chosen while it is stopped."""

    def showEvent(self, _event: Any) -> None:
        self._read()
        self._timer.start()

    def hideEvent(self, _event: Any) -> None:
        self._timer.stop()

    def _read(self) -> None:
        changes = self._changes

        def done(sound: Sound | str) -> None:
            if changes == self._changes and not self._setting:
                self.show_sound(sound if isinstance(sound, Sound) else Sound())

        in_background(read_sound, done)

    def show_sound(self, sound: Sound) -> None:
        if sound.outputs != self._outputs:
            self._outputs = sound.outputs
            self._checks = {}
            group = QButtonGroup(self._card)
            rows = []
            for output in sound.outputs:
                check = self._checks[output.id] = QRadioButton()
                check.setAccessibleName(output.name)
                check.clicked.connect(lambda _=False, o=output: self._on_output(o))
                group.addButton(check)
                glyph = w.Glyph(self.ICONS.get(output.kind, w.SOUND_CARD))
                rows.append(w.Row(output.name, "", check, icon=glyph))
            if not any(o.kind == "tablet" for o in sound.outputs):
                rows.append(w.Row("Device speakers", "Appear here while a device is connected",
                                  icon=w.Glyph(w.TABLET, color="dim")))  # fmt: skip
            self._card.set_rows(rows)
        if sound.default in self._checks:
            self._checks[sound.default].setChecked(True)
        self._volume.setEnabled(sound.volume is not None)
        if sound.volume is not None and not self._slider.isSliderDown():
            self._slider.blockSignals(True)
            self._slider.setValue(round(sound.volume.level * 100))
            self._slider.blockSignals(False)
            self._percent.setText(f"{self._slider.value()}%")
            self._mute.show_on(sound.volume.muted)

    def _on_output(self, output: SoundOutput) -> None:
        self._changes += 1

        def choose() -> str:
            done = asyncio.run(SoundOutputs().choose(output))
            return "" if done else "Windows did not accept it"

        self._window.background(choose, f"Sound plays on {output.name}", self._read)

    def _on_volume(self, value: int) -> None:
        self._percent.setText(f"{value}%")
        self._level = value / 100
        self._changes += 1
        self._send_volume()

    def _send_volume(self) -> None:
        """One change at a time; while dragging, only the latest level matters."""
        if self._setting or self._level is None:
            return
        self._setting = True
        level, self._level = self._level, None

        def done(_result: object) -> None:
            self._setting = False
            self._send_volume()

        in_background(lambda: set_volume(level, None), done)

    def _on_mute(self, muted: bool) -> None:
        self._changes += 1
        in_background(lambda: set_volume(None, muted), lambda _: self._read())


class SettingsPage(w.Page):
    def __init__(self, window: Window) -> None:
        super().__init__("Settings")
        self._window = window
        self._active = False
        self._name: str | None = None
        self._start = w.button("Start", lambda: window.start_stop(not self._active))
        self._host = w.Row("Konkatter", "", self._start, icon=w.Glyph(w.POWER))
        self._login = w.Switch("Start with Windows")
        self._login.flipped.connect(self._on_login)
        self._rename = QLineEdit(maxLength=63)
        self._rename.setAccessibleName("Name of this PC on devices")
        self._rename.setFixedWidth(220)
        self._rename.editingFinished.connect(self._on_rename)
        self.group("General", w.Card(
            self._host,
            w.Row("Start with Windows", "Paired devices connect as soon as you sign in",
                  self._login, icon=w.Glyph(w.PLAY)),
            w.Row("Name of this PC", "How devices list it", self._rename,
                  icon=w.Glyph(w.RENAME)),
        ))  # fmt: skip
        self._wireless = w.Switch("Wireless")
        self._wireless.flipped.connect(self._on_wireless)
        self._wireless_row = w.Row("Wireless", "", self._wireless, icon=w.Glyph(w.WIFI))
        self._firewall = w.button("Allow", self._on_firewall)
        self._firewall.hide()
        self._firewall_row = w.Row("Windows Firewall", "", self._firewall, icon=w.Glyph(w.SHIELD))
        self.group("Network", w.Card(self._wireless_row, self._firewall_row))
        install = w.button(
            "Install", lambda: window.background(install_app, "Android app installed")
        )
        built = APK.exists()
        install.setEnabled(built)
        note = "Install or update it over USB" if built else "This copy does not include the app"
        self._driver = DriverRow(window)
        self._remove = w.button("Remove", self._on_remove_driver)
        self._driver.layout().addWidget(self._remove)
        self._camera = CameraRow(window)
        self.group("Parts", w.Card(
            w.Row("Konkatter for Android", note, install, icon=w.Glyph(w.PHONE)),
            self._driver,
            self._camera,
        ))  # fmt: skip

    def show_state(self, state: HostState) -> None:
        self._active = state.active
        self._start.setText("Stop" if state.active else "Start")
        self._host.set_detail("Running in the background" if state.active else "Stopped")
        self._login.show_on(state.at_login)
        self._wireless.show_on(state.wireless)
        port = state.config.wireless_port
        text = wireless_subtitle(state.snapshot, state.wireless, port)
        self._wireless_row.set_detail(text.split(". If a firewall")[0])
        if self.isVisible():  # reading the rules takes a moment
            in_background(setup.firewall_allowed, self._show_firewall)
        self._driver.refresh()
        self._remove.setVisible(bool(self._driver.installed))
        self._camera.refresh()
        name = host_name(state.config.name)
        if name != self._name and not self._rename.hasFocus():
            self._name = name
            self._rename.setText(name)
        self._rename.setEnabled(not state.config_error)

    def _show_firewall(self, allowed: object) -> None:
        if not isinstance(allowed, bool):  # what went wrong
            return
        self._firewall.setVisible(not allowed)
        self._firewall_row.set_detail(
            "Devices on your network can reach Konkatter" if allowed
            else "Blocks devices on your network. Allow Konkatter to connect without a cable"
        )  # fmt: skip

    def _on_rename(self) -> None:
        name = self._rename.text().strip()
        if name != self._name:
            self._name = None  # show what comes of it: blank goes back to the PC's name
            self._window.save({"name": name})

    def _on_login(self, on: bool) -> None:
        def work() -> str:
            service.set_at_login(on)
            return ""

        self._window.background(work, "Starts with Windows" if on else "Does not start by itself")

    def _on_wireless(self, on: bool) -> None:
        if on:
            with_wireless(self, self._window, lambda: None)
            return
        WirelessSwitch().set(False)
        self._window.poll()

    def _on_firewall(self) -> None:
        self._window.background(setup.allow_firewall, "Allowed in Windows Firewall")

    def _on_remove_driver(self) -> None:
        text = "Devices can no longer be a second screen of this PC. Mirroring still works."
        if w.ask(self, "Remove the extra monitor driver?", text, "Remove"):
            self._window.background(setup.remove_driver, "Extra monitor driver removed")


class DiagnosticsPage(w.Page):
    COLORS = {  # noqa: RUF012
        "ok": "good", "running": "good", "connected": "good", "ready": "good",
        "failed": "bad", "stopped": "bad", "degraded": "warn", "starting": "warn",
    }  # fmt: skip

    def __init__(self, window: Window) -> None:
        super().__init__("Diagnostics")
        self._window = window
        self._card = w.Card()
        self._rows: dict[str, tuple[w.Row, w.Dot]] = {}
        self.group("Status", self._card)
        self.group("Logs", w.Card(
            w.Row("Recent messages", "From the part that runs in the background",
                  w.button("View", self._on_logs), icon=w.Glyph(w.DOCUMENT)),
        ))  # fmt: skip

    def show_state(self, state: HostState) -> None:
        wanted = summary(state.snapshot, state.active)
        labels = [name for name, _, _ in wanted]
        if list(self._rows) != labels:
            self._rows = {}
            for name in labels:
                dot = w.Dot()
                self._rows[name] = (w.Row(name, "", icon=dot), dot)
            self._card.set_rows([row for row, _ in self._rows.values()])
        for name, status, detail in wanted:
            row, dot = self._rows[name]
            row.say(f"{name}: {status}", detail)
            dot.set(self.COLORS.get(status, "dim"))

    def _on_logs(self) -> None:
        in_background(service.recent_log, self._show_logs)

    def _show_logs(self, text: str) -> None:
        dialog = w.Dialog(self, "Logs")
        dialog.resize(900, 600)
        view = QPlainTextEdit(text or "No logs yet.", readOnly=True)
        copy = w.button("Copy", lambda: QGuiApplication.clipboard().setText(text))
        dialog.body.addWidget(view)
        dialog.buttons.addStretch(1)
        dialog.buttons.addWidget(copy)
        dialog.buttons.addWidget(w.button("Close", dialog.accept, "primary"))
        view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())
        dialog.exec()
