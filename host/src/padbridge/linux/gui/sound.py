"""The sound page: where the PC's sound plays, and how loud."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING

from gi.repository import Adw, GLib, Gtk

from padbridge.audio_outputs import SoundOutput, SoundOutputs
from padbridge.display.outputs import physical_outputs
from padbridge.linux.gui.source import HostState, in_background
from padbridge.volume import SystemVolume, VolumeState

if TYPE_CHECKING:
    from padbridge.linux.gui.window import Window

READ_MS = 2000
ICONS = {
    "tablet": "tablet-symbolic",
    "hdmi": "video-display-symbolic",
    "bluetooth": "bluetooth-symbolic",
    "builtin": "audio-speakers-symbolic",
}


@dataclass(frozen=True)
class Sound:
    outputs: tuple[SoundOutput, ...] = ()
    default: str | None = None
    volume: VolumeState | None = None


def read_sound() -> Sound:
    """Blocking."""
    try:
        monitors = {o.product: o.name for o in physical_outputs() if o.product}
    except Exception:  # not GNOME, or it is busy: only the names get worse
        monitors = {}

    async def read() -> Sound:
        outputs, default = await SoundOutputs().read(monitors)
        return Sound(tuple(outputs), default, await SystemVolume().read())

    return asyncio.run(read())


def choose_output(output: SoundOutput) -> str:
    """Blocking: "" or what went wrong."""
    return "" if asyncio.run(SoundOutputs().choose(output)) else "the PC did not accept it"


def set_volume(level: float | None, muted: bool | None) -> None:
    """Blocking."""
    asyncio.run(SystemVolume().apply(level, muted))


class SoundPage(Adw.PreferencesPage):
    def __init__(self, window: Window) -> None:
        super().__init__()
        self._window = window
        self._sound: Sound | None = None
        self._rows: dict[str, tuple[Adw.ActionRow, Gtk.CheckButton]] = {}
        self._none = Gtk.CheckButton()  # never shown: active while no listed output is
        self._showing = False
        self._timer = 0
        self._changes = 0  # what was read before the last change is out of date
        self._level: float | None = None  # waits for the previous wpctl to finish
        self._setting = False

        self._outputs = Adw.PreferencesGroup(title="Play this PC's sound on")
        self._hint = Adw.ActionRow()
        self._outputs.add(self._hint)
        self.add(self._outputs)

        volume = Adw.PreferencesGroup(title="Volume")
        self._scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        self._scale.set_hexpand(True)
        self._scale.set_size_request(140, -1)
        self._scale.update_property([Gtk.AccessibleProperty.LABEL], ["Volume"])
        self._scale.connect("value-changed", self._on_volume)
        self._volume = Adw.ActionRow(title="Level")
        self._volume.add_suffix(self._scale)
        volume.add(self._volume)
        self._mute = Adw.SwitchRow(title="Mute")
        self._mute.connect("notify::active", self._on_mute)
        volume.add(self._mute)
        self.add(volume)
        self._volume_group = volume

        # Other programs change the sound too, so look again, but only while this can be seen.
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def show_state(self, state: HostState) -> None:
        """Nothing here comes from the host: sound can be chosen while it is stopped."""

    def _on_map(self, *_args: object) -> None:
        self._read()
        self._timer = GLib.timeout_add(READ_MS, self._read)

    def _on_unmap(self, *_args: object) -> None:
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _read(self) -> bool:
        changes = self._changes

        def done(sound: Sound | str) -> None:
            if changes == self._changes and not self._setting:
                self.show_sound(sound if isinstance(sound, Sound) else Sound())

        in_background(read_sound, done)
        return True

    def show_sound(self, sound: Sound) -> None:
        self._showing = True
        if self._sound is None or sound.outputs != self._sound.outputs:
            for shown, _ in self._rows.values():
                self._outputs.remove(shown)
            self._outputs.remove(self._hint)
            self._rows = {o.id: self._output_row(o) for o in sound.outputs}
            for shown, _ in self._rows.values():
                self._outputs.add(shown)
            self._outputs.add(self._hint)
        self._sound = sound
        self._none.set_active(True)
        for output_id, (_, check) in self._rows.items():
            check.set_active(output_id == sound.default)
        self._hint.set_visible(not any(o.kind == "tablet" for o in sound.outputs))
        self._hint.set_title("Device speakers" if sound.outputs else "No sound output found")
        self._hint.set_subtitle("Appear here while a device is connected")
        volume = sound.volume
        self._volume_group.set_sensitive(volume is not None)
        if volume is not None:
            self._scale.set_value(round(volume.level * 100))
            self._volume.set_subtitle(f"{volume.level * 100:.0f}%")
            self._mute.set_active(volume.muted)
        self._showing = False

    def _output_row(self, output: SoundOutput) -> tuple[Adw.ActionRow, Gtk.CheckButton]:
        check = Gtk.CheckButton(valign=Gtk.Align.CENTER)
        check.set_group(self._none)
        shown = Adw.ActionRow(title=GLib.markup_escape_text(output.name), activatable_widget=check)
        shown.add_prefix(Gtk.Image(icon_name=ICONS.get(output.kind, "audio-card-symbolic")))
        shown.add_prefix(check)
        check.connect("toggled", self._on_output, output)
        return shown, check

    def _on_output(self, check: Gtk.CheckButton, output: SoundOutput) -> None:
        if self._showing or not check.get_active():
            return
        self._changes += 1
        self._window.background(
            lambda: choose_output(output), f"Sound plays on {output.name}", self._read
        )

    def _on_volume(self, scale: Gtk.Scale) -> None:
        if self._showing:
            return
        self._level = scale.get_value() / 100
        self._volume.set_subtitle(f"{scale.get_value():.0f}%")
        self._changes += 1
        self._send_volume()

    def _send_volume(self) -> None:
        """One wpctl at a time; while dragging, only the latest level is worth setting."""
        if self._setting or self._level is None:
            return
        self._setting = True
        level, self._level = self._level, None

        def done(_result: object) -> None:
            self._setting = False
            self._send_volume()

        in_background(lambda: set_volume(level, None), done)

    def _on_mute(self, switch: Adw.SwitchRow, _param: object) -> None:
        if not self._showing:
            self._changes += 1
            muted = switch.get_active()
            in_background(lambda: set_volume(None, muted), lambda _result: self._read())
