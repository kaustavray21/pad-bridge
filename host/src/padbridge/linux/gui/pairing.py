"""The pairing dialog: compares the 6-digit code with a device (PROTOCOL.md §5.5)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from gi.repository import Adw, GLib, Gtk

from padbridge.control import PairingClient
from padbridge.gui.text import spaced_code


class PairDialog(Adw.Dialog):
    """For the device with ``device_id``, which is asked over the network, or for any."""

    def __init__(
        self, notify: Callable[[str], object], device_id: str | None = None, name: str = ""
    ) -> None:
        super().__init__(title="Pair a device", content_width=420, content_height=440)
        self._report, self._device_id = notify, device_id
        self._client: PairingClient | None = None
        self._finished = False
        self._page = Adw.StatusPage(icon_name="phone-symbolic")
        if device_id:
            self._say(f"Continue on {name}", 'Tap "Pair" when it asks to pair with this PC.')
        else:
            self._say(
                "Waiting for a device",
                "Open Konkatter on the device and choose this PC. "
                "Both must be on the same network.",
            )
        different = Gtk.Button(label="Different", css_classes=["pill"])
        same = Gtk.Button(label="Same code", css_classes=["pill", "suggested-action"])
        different.connect("clicked", lambda *_: self._answer(False))
        same.connect("clicked", lambda *_: self._answer(True))
        self._buttons = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER, visible=False)
        self._buttons.append(different)
        self._buttons.append(same)
        self._page.set_child(self._buttons)
        view = Adw.ToolbarView(content=self._page)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)
        self.connect("closed", self._on_closed)

    def start(self) -> None:
        threading.Thread(target=self._listen, daemon=True).start()

    def _say(self, title: str, description: str) -> None:
        self._page.set_title(GLib.markup_escape_text(title))
        self._page.set_description(GLib.markup_escape_text(description))

    def _listen(self) -> None:
        try:
            client = PairingClient()
        except OSError as exc:
            GLib.idle_add(self.on_event, {"event": "closed", "detail": str(exc)})
            return
        self._client = client
        if self._finished:
            client.close()
            return
        for event in client.events(self._device_id):
            GLib.idle_add(self.on_event, event)

    def _answer(self, accept: bool) -> None:
        self._buttons.set_visible(False)
        self._page.set_description("Now confirm on the device." if accept else "")
        if self._client is not None:
            self._client.answer(accept)

    def on_event(self, event: dict[str, Any]) -> bool:
        kind, detail = event.get("event"), str(event.get("detail", ""))
        if self._finished:
            return False
        if kind == "code":
            device = event.get("device") or "the device"
            self._say(spaced_code(event["code"]), f"Does {device} show the same code?")
            self._page.set_icon_name(None)
            self._buttons.set_visible(True)
        elif kind == "failed":
            self._buttons.set_visible(False)
            self._say("That did not work", f"{detail}. Try again on the device.")
        elif kind == "paired":
            self._report(f"{event.get('device') or 'Device'} paired")
            self.close()
        elif kind == "closed":
            self._buttons.set_visible(False)
            self._say("Pairing is closed", detail)
        return False

    def _on_closed(self, *_args: object) -> None:
        self._finished = True
        if self._client is not None:
            self._client.close()
