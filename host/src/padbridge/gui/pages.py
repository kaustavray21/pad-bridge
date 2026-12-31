"""Settings and diagnostics pages."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from typing import TYPE_CHECKING

from gi.repository import Adw, GLib, Gtk

from padbridge import service
from padbridge.gui.source import APK, HostState, in_background, run
from padbridge.gui.text import summary, wireless_subtitle
from padbridge.transport.discovery import host_name
from padbridge.transport.lan import WirelessSwitch

if TYPE_CHECKING:
    from padbridge.gui.window import Window


def button(label: str, handler: Callable[[], object], *classes: str) -> Gtk.Button:
    made = Gtk.Button(label=label, valign=Gtk.Align.CENTER, css_classes=list(classes))
    made.connect("clicked", lambda *_: handler())
    return made


def row(title: str, subtitle: str, *suffixes: Gtk.Widget) -> Adw.ActionRow:
    made = Adw.ActionRow(
        title=GLib.markup_escape_text(title), subtitle=GLib.markup_escape_text(subtitle)
    )
    for widget in suffixes:
        made.add_suffix(widget)
    return made


def start_stop(window: Window, start: bool) -> None:
    def work() -> str:
        if start and not service.unit_dir().joinpath(service.UNIT_NAME).exists():
            service.install()
            return ""
        return run("systemctl", "--user", "start" if start else "stop", service.UNIT_NAME)

    window.background(work, "PadBridge started" if start else "PadBridge stopped")


class SettingsPage(Adw.PreferencesPage):
    def __init__(self, window: Window) -> None:
        super().__init__()
        self._window = window
        self._active = False
        self._name: str | None = None  # as last shown, to leave alone what is being typed
        self._showing = False  # the switches follow the state; that is no click

        general = Adw.PreferencesGroup(title="General")
        self._start = button("Start", lambda: start_stop(window, not self._active))
        self._host = row("PadBridge", "", self._start)
        general.add(self._host)
        self._login = Adw.SwitchRow(
            title="Start at login", subtitle="Paired devices connect as soon as you log in"
        )
        self._login.connect("notify::active", self._on_login)
        general.add(self._login)
        self.add(general)

        self._rename = Adw.EntryRow(title="Name of this PC on devices", show_apply_button=True)
        self._rename.connect("apply", self._on_rename)
        general.add(self._rename)

        network = Adw.PreferencesGroup(title="Network")
        self._wireless = Adw.SwitchRow(title="Wireless")
        self._wireless.connect("notify::active", self._on_wireless)
        network.add(self._wireless)
        self.add(network)

        app = Adw.PreferencesGroup(title="Android app")
        built = APK.exists()
        install = button(
            "Install",
            lambda: window.background(
                lambda: run("adb", "install", "-r", str(APK)), "Android app installed"
            ),
        )
        install.set_sensitive(built)
        note = "Install or update it over USB" if built else "Build it first"
        app.add(row("PadBridge for Android", note, install))
        self.add(app)

    def show_state(self, state: HostState) -> None:
        self._showing = True
        self._active = state.active
        self._start.set_label("Stop" if state.active else "Start")
        self._host.set_subtitle("Running in the background" if state.active else "Stopped")
        self._login.set_active(state.at_login)
        self._wireless.set_active(state.wireless)
        subtitle = wireless_subtitle(state.snapshot, state.wireless, state.config.wireless_port)
        self._wireless.set_subtitle(GLib.markup_escape_text(subtitle))
        name = host_name(state.config.name)
        if name != self._name:
            self._name = name
            self._rename.set_text(name)
        self._rename.set_sensitive(not state.config_error)
        self._showing = False

    def _on_rename(self, entry: Adw.EntryRow) -> None:
        self._name = None  # show what comes of it: blank goes back to the hostname
        self._window.save({"name": entry.get_text().strip()})

    def _on_login(self, switch: Adw.SwitchRow, _param: object) -> None:
        if self._showing:
            return
        on = switch.get_active()

        def work() -> str:
            service.set_at_login(on)
            return ""

        self._window.background(work, "Starts at login" if on else "Does not start at login")

    def _on_wireless(self, switch: Adw.SwitchRow, _param: object) -> None:
        if not self._showing:
            WirelessSwitch().set(switch.get_active())
            self._window.poll()


class DiagnosticsPage(Adw.PreferencesPage):
    def __init__(self, window: Window) -> None:
        super().__init__()
        self._window = window
        self._group = Adw.PreferencesGroup(title="Status")
        self._rows: dict[str, Adw.ActionRow] = {}
        self.add(self._group)
        logs = Adw.PreferencesGroup(title="Logs")
        logs.add(row("Recent messages", "From the PadBridge host", button("View", self._on_logs)))
        self.add(logs)

    def show_state(self, state: HostState) -> None:
        wanted = summary(state.snapshot, state.active)
        labels = [label for label, _, _ in wanted]
        if list(self._rows) != labels:
            for old in self._rows.values():
                self._group.remove(old)
            self._rows = {label: Adw.ActionRow(subtitle_selectable=True) for label in labels}
            for new in self._rows.values():
                self._group.add(new)
        for label, status, detail in wanted:
            self._rows[label].set_title(GLib.markup_escape_text(f"{label}: {status}"))
            self._rows[label].set_subtitle(GLib.markup_escape_text(detail))

    def _on_logs(self) -> None:
        def read() -> str:
            command = ["journalctl", "--user", "-u", service.UNIT_NAME, "-n", "200", "-o", "cat"]
            return subprocess.run(
                command, capture_output=True, text=True, check=False, timeout=20
            ).stdout

        in_background(read, self._show_logs)

    def _show_logs(self, text: str) -> None:
        view = Gtk.TextView(
            editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR,
            left_margin=12, right_margin=12, top_margin=12, bottom_margin=12,
        )  # fmt: skip
        view.get_buffer().set_text(text or "No logs yet.")
        box = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=view))
        box.add_top_bar(Adw.HeaderBar())
        dialog = Adw.Dialog(title="Logs", content_width=860, content_height=560, child=box)
        dialog.present(self._window)


def pair_over_usb() -> str:
    return run(sys.executable, "-m", "padbridge", "pair")
