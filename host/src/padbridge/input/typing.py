"""Typing: protocol ``key`` and ``text`` -> key presses on the PC (PROTOCOL.md §8).

What is typed is never logged.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

log = logging.getLogger("padbridge.input")

RETURN, TAB = 0xFF0D, 0xFF09
MAX_KEYSYM = 0x1FFFFFFF
MAX_TEXT = 4096


class KeyBackend(Protocol):
    def type_key(self, keysym: int, pressed: bool) -> None: ...


def keysym_of(char: str) -> int:
    """The X11 keysym of a character. Raises ValueError for control characters."""
    if char == "\n":
        return RETURN
    if char == "\t":
        return TAB
    code = ord(char)
    if code < 0x20 or 0x7F <= code < 0xA0:
        raise ValueError("text holds a control character")
    return code if code < 0x100 else 0x1000000 + code


class Typist:
    def __init__(self, backend: KeyBackend) -> None:
        self._backend = backend
        self.pressed: set[int] = set()

    def key(self, keysym: Any, pressed: Any) -> None:
        """Raises ValueError for malformed values."""
        if type(keysym) is not int or not 0 < keysym <= MAX_KEYSYM or not isinstance(pressed, bool):
            raise ValueError("key needs keysym and pressed")
        if not pressed and keysym not in self.pressed:
            return
        self._backend.type_key(keysym, pressed)
        (self.pressed.add if pressed else self.pressed.discard)(keysym)

    def text(self, text: Any) -> None:
        if not isinstance(text, str) or not 0 < len(text) <= MAX_TEXT:
            raise ValueError("text needs some text")
        for keysym in [keysym_of(char) for char in text]:  # all checked before the first is typed
            self._backend.type_key(keysym, True)
            self._backend.type_key(keysym, False)

    def release_all(self) -> None:
        for keysym in sorted(self.pressed):
            try:
                self._backend.type_key(keysym, False)
            except Exception as exc:  # the session may already be gone
                log.debug("key release failed", extra={"fields": {"detail": str(exc)}})
        self.pressed.clear()
