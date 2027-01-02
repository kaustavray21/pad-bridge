"""Which text box has the cursor, on Windows: from UI Automation, as screen readers ask it."""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from padbridge.input.text_focus import Rect

log = logging.getLogger("padbridge.input")

EDIT, DOCUMENT = 50004, 50030
# also combo box, custom, group: web editors; spinner: number and date fields of web forms
WITH_VALUE = {EDIT, DOCUMENT, 50003, 50025, 50026, 50016}
TERMINALS = {"TermControl", "ConsoleWindowClass"}
TYPE, CLASS, ENABLED, HAS_VALUE, READ_ONLY = 30003, 30012, 30010, 30043, 30046
TALL = 120  # pixels; the keyboard goes below the tapped line of a taller box
LINE = 48
ANSWER_SECONDS = 1.5  # a program that hangs does not answer
FIRST_SECONDS = 8.0  # right after an installation, comtypes first writes its module
AROUND = 4  # elements to look at around a text box without a size


@dataclass(frozen=True)
class Element:
    kind: int
    class_name: str
    enabled: bool
    has_value: bool
    read_only: bool
    rect: Rect


def editable(element: Element) -> bool:
    if not element.enabled:
        return False
    if element.class_name in TERMINALS:
        return True
    if element.has_value:  # a web page is a document too, but a read-only one
        return element.kind in WITH_VALUE and not element.read_only
    return element.kind in (EDIT, DOCUMENT)


def line_at(rect: Rect, y: float | None) -> Rect:
    if rect.h <= TALL:
        return rect
    middle = y if y is not None and rect.y <= y < rect.y + rect.h else rect.y + LINE / 2
    top = min(max(middle - LINE / 2, rect.y), rect.y + rect.h - LINE)
    return Rect(rect.x, top, rect.w, LINE)


class _Automation:
    """Used from one thread, where COM was started."""

    def __init__(self) -> None:
        import comtypes
        from comtypes.client import CreateObject, GetModule

        comtypes.CoInitialize()
        GetModule("UIAutomationCore.dll")
        from comtypes.gen.UIAutomationClient import CUIAutomation, IUIAutomation

        self._api = CreateObject(CUIAutomation, interface=IUIAutomation)

    def focused(self) -> Element | None:
        item = self._api.GetFocusedElement()
        if not item:
            return None
        get = item.GetCurrentPropertyValue
        return Element(
            int(get(TYPE)), str(get(CLASS) or ""), bool(get(ENABLED)), bool(get(HAS_VALUE)),
            bool(get(READ_ONLY)),
            self._place(item),
        )  # fmt: skip

    def _place(self, item: Any) -> Rect:
        """VS Code's text box has no size; the element around it has."""
        for _ in range(AROUND):
            box = item.CurrentBoundingRectangle
            if box.right > box.left and box.bottom > box.top:
                return Rect(box.left, box.top, box.right - box.left, box.bottom - box.top)
            item = self._api.RawViewWalker.GetParentElement(item)
            if not item:
                break
        return Rect(0, 0, 0, 0)


class UiaTextFinder:
    def __init__(self, automation: Callable[[], Any] = _Automation) -> None:
        self._make = automation
        self._automation: Any = None
        self._thread: ThreadPoolExecutor | None = None
        self._complained = False
        self._line: float | None = None

    def open(self) -> None:
        if self._thread is None:
            self._thread = ThreadPoolExecutor(1, thread_name_prefix="text-focus")
        self._ask(FIRST_SECONDS)

    def _ask(self, seconds: float = ANSWER_SECONDS) -> Element | None:
        if self._thread is None:
            return None

        def read() -> Element | None:
            if self._automation is None:
                self._automation = self._make()
            return self._automation.focused()

        try:
            return self._thread.submit(read).result(seconds)
        except Exception as exc:  # COM's errors share no base class with others
            if self._automation is None and not self._complained:
                self._complained = True
                log.warning("text boxes unknown", extra={"fields": {"detail": repr(exc)}})
            return None

    def mark(self) -> int:
        return 0

    def find(self, x: float, y: float, mark: int) -> Rect | None:
        element = self._ask()
        if element is None or not editable(element) or not element.rect.holds(x, y):
            return None
        self._line = y
        return line_at(element.rect, y)

    def current(self) -> Rect | None:
        element = self._ask()
        if element is None or not editable(element):
            return None
        return line_at(element.rect, self._line)

    def close(self) -> None:
        thread, self._thread = self._thread, None
        self._automation = None
        if thread is not None:
            thread.shutdown(wait=False, cancel_futures=True)
