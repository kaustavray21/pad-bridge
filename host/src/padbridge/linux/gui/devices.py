"""The devices page: paired devices, those found on the network, and what to do with them."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING

from gi.repository import Adw, GLib, Gtk

from padbridge.control import run_command
from padbridge.gui.text import device_subtitle, search_hint
from padbridge.linux.gui.pages import button, pair_over_usb, row, start_stop
from padbridge.linux.gui.pairing import PairDialog
from padbridge.linux.gui.source import HostState
from padbridge.nearby import CONNECTED, NEW, Listed, NearbyBrowser, device_list
from padbridge.search import FINISHED, IDLE, SEARCHING, Search
from padbridge.transport.lan import WirelessSwitch

if TYPE_CHECKING:
    from padbridge.linux.gui.window import Window

SEARCH_LABELS = {IDLE: "Search", SEARCHING: "Stop", FINISHED: "Search again"}


def call_later(seconds: float, call: Callable[[], None]) -> Callable[[], None]:
    timer = GLib.timeout_add(int(seconds * 1000), lambda: (call(), GLib.SOURCE_REMOVE)[1])
    return lambda: GLib.source_remove(timer)


class DevicesPage(Adw.PreferencesPage):
    def __init__(self, window: Window) -> None:
        super().__init__()
        self._window = window
        self._state = HostState()
        self._busy: set[str] = set()  # devices asked to connect or disconnect
        self._shown: list[tuple[str, ...]] | None = None
        self._rows: list[tuple[Adw.PreferencesGroup, Gtk.Widget]] = []
        self._device_rows: list[Adw.ActionRow] = []
        self._search = Search(
            NearbyBrowser(lambda: self._search.changed()), call_later, self._refresh
        )

        self._stopped = Adw.PreferencesGroup(visible=False)
        start = button("Start", lambda: start_stop(window, True), "suggested-action")
        self._stopped.add(row("PadBridge is stopped", "Devices cannot connect", start))
        self.add(self._stopped)
        self._paired = Adw.PreferencesGroup(title="Your devices")
        self.add(self._paired)
        searching = Gtk.Box(spacing=8, css_classes=["dim-label"])
        searching.append(Adw.Spinner())
        searching.append(Gtk.Label(label="Searching"))
        self._searching = searching
        # The same button all the time, so that the keyboard focus stays on it.
        self._search_button = button("Search", self._search_or_stop)
        suffix = Gtk.Box(spacing=12)
        suffix.append(searching)
        suffix.append(self._search_button)
        self._nearby = Adw.PreferencesGroup(title="Nearby", header_suffix=suffix)
        self.add(self._nearby)
        other = Adw.PreferencesGroup(title="Not listed?")
        other.add(
            row("Pair from the device", "Choose this PC there and compare a code",
                button("Pair", self._pair_any))
        )  # fmt: skip
        other.add(
            row("Pair over USB", "Sends the key through the cable, without a code",
                button("Pair", self._pair_usb))
        )  # fmt: skip
        self.add(other)
        # Nothing searches by itself, and nothing goes on searching for a page nobody sees.
        self.connect("map", lambda *_: self._refresh())
        self.connect("unmap", lambda *_: self._search.clear())

    def _search_or_stop(self) -> None:
        if self._search.state == SEARCHING:
            self._search.finish()
        elif self.get_mapped():  # GTK delivers a key press late, perhaps after leaving the page
            self._search.start()

    def show_state(self, state: HostState) -> None:
        self._state = state
        self._refresh()

    def _refresh(self) -> None:
        state = self._state
        session = (state.snapshot or {}).get("session")
        self.show_devices(device_list(state.known, self._search.found, session))

    def show_devices(self, devices: list[Listed]) -> None:
        self._stopped.set_visible(not self._state.active and self._state.snapshot is None)
        search = self._search
        self._searching.set_visible(search.state == SEARCHING)
        self._search_button.set_label(SEARCH_LABELS[search.state])
        hint = search_hint(search.error, self._state.wireless, search.state)
        now = datetime.now().astimezone()
        shape = [(d.state, d.name, d.key_id or "", d.device_id or "") for d in devices]
        shape.append((*hint, *sorted(self._busy)))
        # New rows only when something else is listed: a click or the keyboard focus must
        # not get lost because a delay changed by a millisecond.
        if shape != self._shown:
            self._shown = shape
            for group, widget in self._rows:
                group.remove(widget)
            self._device_rows = [self._device_row(d) for d in devices]
            self._rows = [
                (self._nearby if d.state == NEW else self._paired, r)
                for d, r in zip(devices, self._device_rows, strict=True)
            ]
            if all(d.state == NEW for d in devices):
                self._rows.append((self._paired, row("No device yet", "Pair one below")))
            if not any(d.state == NEW for d in devices):
                self._rows.append((self._nearby, row(*hint)))
            for group, widget in self._rows:
                group.add(widget)
        for device, shown in zip(devices, self._device_rows, strict=True):
            shown.set_subtitle(GLib.markup_escape_text(device_subtitle(device, now)))

    def _device_row(self, device: Listed) -> Adw.ActionRow:
        made = row(device.name, "")
        made.add_prefix(Gtk.Image(icon_name="tablet-symbolic"))
        if (device.key_id or device.device_id) in self._busy:
            made.add_suffix(Adw.Spinner(valign=Gtk.Align.CENTER))
        elif device.state == CONNECTED:
            made.add_suffix(button("Disconnect", lambda: self._run("disconnect", device)))
        elif device.can_ask:
            made.add_suffix(
                button("Connect", lambda: self._run("connect", device), "suggested-action")
            )
        elif device.state == NEW:
            made.add_suffix(button("Pair", lambda: self._pair(device), "suggested-action"))
        if device.key_id:
            forget = Gtk.Button(
                icon_name="user-trash-symbolic", tooltip_text=f"Forget {device.name}",
                valign=Gtk.Align.CENTER, css_classes=["flat"],
            )  # fmt: skip
            forget.connect("clicked", lambda *_: self._ask_forget(device))
            made.add_suffix(forget)
        return made

    def _run(self, command: str, device: Listed) -> None:
        if command == "connect":
            self._search.finish()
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

    def _ask_forget(self, device: Listed) -> None:
        dialog = Adw.AlertDialog(
            heading=f"Forget {device.name}?",
            body="It can no longer connect to this PC until you pair it again.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("forget", "Forget")
        dialog.set_response_appearance("forget", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.connect(
            "response", lambda _d, answer: answer == "forget" and self._run("forget", device)
        )
        dialog.present(self._window)

    def _pair(self, device: Listed) -> None:
        self._open_pairing(PairDialog(self._window.notify_user, device.device_id, device.name))

    def _pair_any(self) -> None:
        self._open_pairing(PairDialog(self._window.notify_user))

    def _open_pairing(self, dialog: PairDialog) -> None:
        self._search.finish()
        WirelessSwitch().set(True)
        self._window.poll()
        dialog.start()
        dialog.present(self._window)

    def _pair_usb(self) -> None:
        self._window.background(pair_over_usb, "Device paired")
