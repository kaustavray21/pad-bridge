"""The pairing dialog: compares the 6-digit code with a device (PROTOCOL.md §5.5)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget

from padbridge.control import PairingClient
from padbridge.gui.text import spaced_code
from padbridge.windows.gui import widgets as w
from padbridge.windows.gui.work import on_main


class PairDialog(QDialog):
    """For the device with ``device_id``, which is asked over the network, or for any."""

    def __init__(
        self, parent: QWidget, notify: Callable[[str], object], device_id: str | None = None,
        name: str = "",
    ) -> None:  # fmt: skip
        super().__init__(parent)
        self.setWindowTitle("Pair a device")
        self.setFixedSize(430, 380)
        self._report, self._device_id = notify, device_id
        self._client: PairingClient | None = None
        self._over = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFocus()
        box = QVBoxLayout(self)
        box.setContentsMargins(32, 30, 32, 26)
        box.setSpacing(14)
        middle = Qt.AlignmentFlag.AlignHCenter
        self._icon = w.Badge(w.TABLET, 72)
        self._title, self._text = w.label("", "hero", wrap=True), w.label("", "dim", wrap=True)
        self._code = w.label("", "code")
        self._spinner = w.Spinner(26)
        box.addStretch(1)
        box.addWidget(self._icon, alignment=middle)
        for part in (self._code, self._title, self._text):
            part.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.addWidget(part)
        box.addWidget(self._spinner, alignment=middle)
        box.addStretch(1)
        self._answers = QWidget()
        line = QHBoxLayout(self._answers)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(12)
        line.addWidget(w.button("Different", lambda: self._answer(False)))
        line.addWidget(w.button("Same code", lambda: self._answer(True), "primary"))
        box.addWidget(self._answers)
        self._close = w.button("Cancel", self.close)
        box.addWidget(self._close)
        self._code.hide()
        self._answers.hide()
        if device_id:
            self._say(f"Continue on {name}", 'Tap "Pair" when it asks to pair with this PC.')
        else:
            self._say(
                "Waiting for a device",
                "Open PadBridge on the device and choose this PC. "
                "Both must be on the same network.",
            )
        self.finished.connect(self._on_closed)

    def start(self) -> None:
        threading.Thread(target=self._listen, daemon=True).start()

    def _say(self, title: str, text: str) -> None:
        self._title.setText(title)
        self._text.setText(text)

    def _listen(self) -> None:
        try:
            client = PairingClient()
        except OSError as exc:
            on_main(self.on_event, {"event": "closed", "detail": str(exc)})
            return
        self._client = client
        if self._over:
            client.close()
            return
        for event in client.events(self._device_id):
            on_main(self.on_event, event)

    def _answer(self, accept: bool) -> None:
        self._show_code("")
        self._spinner.setVisible(accept)
        if accept:
            self._say("Now confirm on the device", "")
        if self._client is not None:
            self._client.answer(accept)

    def _show_code(self, code: str) -> None:
        self._code.setText(spaced_code(code) if code else "")
        for part in (self._code, self._answers):
            part.setVisible(bool(code))
        self._icon.setVisible(not code)
        self._spinner.setVisible(not code)

    def on_event(self, event: dict[str, Any]) -> None:
        kind, detail = event.get("event"), str(event.get("detail", ""))
        if self._over:
            return
        if kind == "code":
            self._show_code(event["code"])
            device = event.get("device") or "the device"
            self._say(f"Does {device} show the same code?", "")
        elif kind == "failed":
            self._show_code("")
            self._say("That did not work", f"{detail}. Try again on the device.")
        elif kind == "paired":
            self._report(f"{event.get('device') or 'Device'} paired")
            self.accept()
        elif kind == "closed":
            self._show_code("")
            self._spinner.hide()
            self._say("Pairing is closed", detail[:1].upper() + detail[1:])
            self._close.setText("Close")

    def _on_closed(self, *_args: object) -> None:
        self._over = True
        if self._client is not None:
            self._client.close()
