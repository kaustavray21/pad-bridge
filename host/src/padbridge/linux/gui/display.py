"""The display page: what devices show, and how large, smooth, and sharp it is."""

from __future__ import annotations

from typing import TYPE_CHECKING

from gi.repository import Adw, GLib, Gtk

from padbridge.gui.choices import QUALITIES, RATES, SIZES, Choice, position, with_current
from padbridge.gui.text import display_status
from padbridge.linux.gui.source import HostState

if TYPE_CHECKING:
    from padbridge.linux.gui.window import Window


class ChoiceRow(Adw.ComboRow):
    """A setting in plain words. The explanation of the current choice is the subtitle."""

    def __init__(self, window: Window, title: str, keys: tuple[str, ...],
                 choices: tuple[Choice, ...]) -> None:  # fmt: skip
        super().__init__(title=title)
        self._window, self._keys, self._usual = window, keys, choices
        self._choices: tuple[Choice, ...] = ()
        self._showing = False
        self.connect("notify::selected", self._on_selected)

    def show(self, value: tuple[int, ...]) -> None:
        self._showing = True
        choices = with_current(self._usual, value)
        if choices != self._choices:
            self._choices = choices
            self.set_model(Gtk.StringList.new([c.label for c in choices]))
        at = position(choices, value)
        self.set_selected(at)
        self.set_subtitle(GLib.markup_escape_text(choices[at].detail))
        self._showing = False

    def _on_selected(self, *_args: object) -> None:
        if self._showing or self.get_selected() >= len(self._choices):
            return
        choice = self._choices[self.get_selected()]
        self.set_subtitle(GLib.markup_escape_text(choice.detail))
        self._window.save(dict(zip(self._keys, choice.value, strict=True)))


class DisplayPage(Adw.PreferencesPage):
    def __init__(self, window: Window) -> None:
        super().__init__()
        now = Adw.PreferencesGroup(title="Now")
        self._now = Adw.ActionRow()
        now.add(self._now)
        self.add(now)
        self._picture = Adw.PreferencesGroup(title="Picture")
        self._size = ChoiceRow(window, "Size", ("video.width", "video.height"), SIZES)
        self._rate = ChoiceRow(window, "Movement", ("video.fps",), RATES)
        self._quality = ChoiceRow(window, "Quality", ("video.bitrate_kbps",), QUALITIES)
        for setting in (self._size, self._rate, self._quality):
            self._picture.add(setting)
        self.add(self._picture)

    def show_state(self, state: HostState) -> None:
        title, detail = display_status(state.snapshot, state.active)
        self._now.set_title(GLib.markup_escape_text(title))
        self._now.set_subtitle(GLib.markup_escape_text(detail))
        video = state.config.video
        self._size.show((video.width, video.height))
        self._rate.show((video.fps,))
        self._quality.show((video.bitrate_kbps,))
        self._picture.set_sensitive(not state.config_error)
