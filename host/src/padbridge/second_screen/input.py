"""The PC's mouse and keyboard over the second screen's window, as Android input (§7.8).

The viewer reports events in fractions of the picture (see ``viewer.to_picture``); this
turns them into scrcpy control messages for the second display: a mouse pointer (hover,
buttons, wheel) and keys. Typed characters go as text, so any language and layout works;
shortcuts and special keys go as Android key codes with their modifiers.
"""

from __future__ import annotations

from typing import Any

from padbridge.second_screen import scrcpy

# MotionEvent actions and buttons.
ACTION_DOWN, ACTION_UP, ACTION_MOVE, ACTION_HOVER_MOVE = 0, 1, 2, 7
BUTTON_PRIMARY, BUTTON_SECONDARY, BUTTON_TERTIARY = 1, 2, 4
GDK_BUTTONS = {1: BUTTON_PRIMARY, 2: BUTTON_TERTIARY, 3: BUTTON_SECONDARY}
GDK_KEY_BUTTONS = {8: 4, 9: 125}  # mouse back/forward buttons: KEYCODE_BACK, KEYCODE_FORWARD

# KeyEvent actions, meta states, and key codes (android.view.KeyEvent).
KEY_DOWN, KEY_UP = 0, 1
META_SHIFT, META_ALT, META_CTRL, META_META = 0x41, 0x12, 0x3000, 0x30000
KEYCODES: dict[str, int] = {
    "Return": 66, "KP_Enter": 66, "BackSpace": 67, "Delete": 112, "Tab": 61,
    "ISO_Left_Tab": 61, "Escape": 111, "Left": 21, "Right": 22, "Up": 19, "Down": 20,
    "Home": 122, "End": 123, "Page_Up": 92, "Page_Down": 93, "Insert": 124, "space": 62,
    "minus": 69, "equal": 70, "bracketleft": 71, "bracketright": 72, "backslash": 73,
    "semicolon": 74, "apostrophe": 75, "slash": 76, "comma": 55, "period": 56, "grave": 68,
    "Menu": 82, "XF86Back": 4, "XF86Forward": 125, "XF86AudioRaiseVolume": 24,
    "XF86AudioLowerVolume": 25, "XF86AudioMute": 164, "XF86AudioPlay": 85,
    "XF86AudioNext": 87, "XF86AudioPrev": 88,
}  # fmt: skip
KEYCODES |= {chr(ord("a") + i): 29 + i for i in range(26)}
KEYCODES |= {chr(ord("A") + i): 29 + i for i in range(26)}
KEYCODES |= {str(i): 7 + i for i in range(10)}
KEYCODES |= {f"F{i}": 130 + i for i in range(1, 13)}


def _meta(event: dict[str, Any]) -> int:
    return (
        (META_SHIFT if event.get("shift") else 0)
        | (META_CTRL if event.get("ctrl") else 0)
        | (META_ALT if event.get("alt") else 0)
        | (META_META if event.get("super") else 0)
    )


def _fraction(value: Any) -> float:
    return min(max(float(value), 0.0), 1.0) if isinstance(value, int | float) else 0.0


class InputMapper:
    """Viewer events to control messages for a display of ``width`` x ``height``."""

    def __init__(self, width: int, height: int) -> None:
        self.width, self.height = width, height
        self.buttons = 0
        self.x = self.y = 0

    def resize(self, width: int, height: int) -> None:
        self.width, self.height = width, height

    def _at(self, event: dict[str, Any]) -> None:
        if "x" in event and "y" in event:
            self.x = round(_fraction(event["x"]) * (self.width - 1))
            self.y = round(_fraction(event["y"]) * (self.height - 1))

    def _touch(self, action: int, *, action_button: int = 0) -> bytes:
        return scrcpy.encode_touch(
            action, self.x, self.y, self.width, self.height,
            pressure=1.0 if self.buttons or action == ACTION_UP else 0.0,
            buttons=self.buttons, action_button=action_button,
        )  # fmt: skip

    def handle(self, event: dict[str, Any]) -> list[bytes]:
        kind = event.get("t")
        if kind == "move":
            self._at(event)
            return [self._touch(ACTION_MOVE if self.buttons else ACTION_HOVER_MOVE)]
        if kind == "button":
            return self._button(event)
        if kind == "scroll":
            dx, dy = event.get("dx", 0), event.get("dy", 0)
            if not isinstance(dx, int | float) or not isinstance(dy, int | float):
                return []
            # GTK: positive dy scrolls down; Android: positive vscroll scrolls up.
            return [scrcpy.encode_scroll(self.x, self.y, self.width, self.height, dx, -dy)]
        if kind == "key":
            return self._key(event)
        return []

    def _button(self, event: dict[str, Any]) -> list[bytes]:
        number, down = event.get("b"), bool(event.get("down"))
        if number in GDK_KEY_BUTTONS:
            return [scrcpy.encode_keycode(KEY_DOWN if down else KEY_UP, GDK_KEY_BUTTONS[number])]
        button = GDK_BUTTONS.get(number)  # type: ignore[arg-type]
        if button is None:
            return []
        self._at(event)
        if down:
            first = self.buttons == 0
            self.buttons |= button
            return [self._touch(ACTION_DOWN if first else ACTION_MOVE, action_button=button)]
        if not self.buttons & button:
            return []
        self.buttons &= ~button
        last = self.buttons == 0
        return [self._touch(ACTION_UP if last else ACTION_MOVE, action_button=button)]

    def _key(self, event: dict[str, Any]) -> list[bytes]:
        down = bool(event.get("down"))
        text = event.get("text")
        shortcut = event.get("ctrl") or event.get("alt") or event.get("super")
        if isinstance(text, str) and text and not shortcut:
            return [scrcpy.encode_text(text)] if down else []
        keycode = KEYCODES.get(str(event.get("name", "")))
        if keycode is None:
            return []
        return [scrcpy.encode_keycode(KEY_DOWN if down else KEY_UP, keycode, _meta(event))]
