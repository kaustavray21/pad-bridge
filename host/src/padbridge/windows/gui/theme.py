"""Colours and the style sheet, for Windows' light and dark mode and its accent colour.

Text has four sizes: 28 for a page, 20 for the one thing that matters most, 14, and 12 for
explanations. Spaces are 4, 8, 12, 16, or 24."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

from padbridge.windows.gui import frame

ICON = Path(__file__).with_name("icon.svg")
GLYPH_FONTS = ["Segoe Fluent Icons", "Segoe MDL2 Assets"]


@dataclass(frozen=True)
class Colors:
    window: str
    side: str
    card: str
    hover: str
    line: str
    text: str
    dim: str
    accent: str
    on_accent: str
    accent_soft: str
    good: str
    warn: str
    bad: str
    track: str
    layer: str  # over Mica
    edge: str
    glide: str  # over Mica, under the mouse or chosen


DARK = Colors(
    window="#202020", side="#1C1C1C", card="#2D2D2D", hover="#383838", line="#3A3A3A",
    text="#FFFFFF", dim="#C5C5C5", accent="#4CC2FF", on_accent="#000000", accent_soft="#21404F",
    good="#6CCB5F", warn="#FCE100", bad="#FF99A4", track="#9A9A9A",
    layer="rgba(58, 58, 58, 77)", edge="rgba(0, 0, 0, 45)", glide="rgba(255, 255, 255, 18)",
)  # fmt: skip
LIGHT = Colors(
    window="#F9F9F9", side="#F3F3F3", card="#FFFFFF", hover="#F0F0F0", line="#E8E8E8",
    text="#1A1A1A", dim="#5D5D5D", accent="#0067C0", on_accent="#FFFFFF", accent_soft="#DCEBF8",
    good="#0F7B0F", warn="#9D5D00", bad="#C42B1C", track="#868686",
    layer="rgba(255, 255, 255, 128)", edge="rgba(0, 0, 0, 18)", glide="rgba(0, 0, 0, 12)",
)  # fmt: skip
READABLE = 4.5  # WCAG AA for text


def _light(color: str) -> float:
    parts = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
             for v in QColor(color).getRgbF()[:3])  # fmt: skip
    return sum(part * share for part, share in zip(parts, (0.2126, 0.7152, 0.0722), strict=True))


def contrast(a: str, b: str) -> float:
    low, high = sorted((_light(a), _light(b)))
    return (high + 0.05) / (low + 0.05)


def with_accent(c: Colors, shades: list[str], dark: bool) -> Colors:
    """``c`` with Windows' accent colour, in the shade that Windows' own apps use. It is
    also the colour of text, so it is moved towards the text's until it can be read."""
    if not shades:
        return c
    accent = shades[1 if dark else 4]
    for _ in range(20):
        if min(contrast(accent, x) for x in (c.card, c.window)) >= READABLE:
            break
        accent = _mix(accent, c.text, 0.1)
    for percent in range(22 if dark else 12, 0, -2):  # a tint that text is readable on
        soft = _mix(c.card, accent, percent / 100)
        if min(contrast(x, soft) for x in (accent, c.dim)) >= READABLE:
            break
    else:
        soft = c.card
    on = max(("#000000", "#FFFFFF"), key=lambda ink: contrast(ink, accent))
    return replace(c, accent=accent, on_accent=on, accent_soft=soft)


def style(c: Colors, mica: bool = False) -> str:
    behind = "transparent" if mica else c.side
    layer = c.layer if mica else c.window
    return f"""
    * {{ font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 14px; color: {c.text}; }}
    QDialog {{ background: {c.window}; }}
    QMainWindow, #whole, #side {{ background: {behind}; }}
    #content {{ background: {layer}; border: 1px solid {c.edge}; border-right: none;
        border-bottom: none; border-top-left-radius: 8px; }}
    #page {{ background: transparent; }}
    #brand {{ font-weight: 600; }}
    QLabel {{ background: transparent; }}
    QLabel#title {{ font-family: "Segoe UI Variable Display", "Segoe UI";
        font-size: 28px; font-weight: 600; }}
    QLabel#group {{ font-weight: 600; }}
    QLabel#chip {{ background: {c.hover}; border-radius: 12px; padding: 4px 12px;
        font-size: 12px; }}
    QLabel#hero {{ font-family: "Segoe UI Variable Display", "Segoe UI";
        font-size: 20px; font-weight: 600; }}
    QLabel#code {{ font-family: "Segoe UI Variable Display", "Segoe UI";
        font-size: 46px; font-weight: 600; color: {c.accent}; }}
    QLabel#dim {{ color: {c.dim}; font-size: 12px; }}
    QLabel#badge {{ background: {c.accent_soft}; border-radius: 22px; color: {c.accent}; }}
    #card {{ background: {c.card}; border: none; border-radius: 8px; }}
    #line {{ background: {c.line}; }}
    #banner {{ background: {c.accent_soft}; border-radius: 8px; }}
    #toast {{ background: {c.text}; border-radius: 8px; }}
    #toast QLabel {{ color: {c.window}; }}
    QScrollArea {{ border: none; background: transparent; }}
    QPushButton {{ background: {c.hover}; border: 1px solid {c.line}; border-radius: 4px;
        padding: 6px 16px; }}
    QPushButton:hover {{ background: {c.line}; }}
    QPushButton:pressed {{ background: {c.line}; }}
    QPushButton:disabled {{ color: {c.track}; }}
    QPushButton:focus {{ border: 2px solid {c.accent}; padding: 5px 15px; }}
    QPushButton#primary {{ background: {c.accent}; border: 1px solid {c.accent};
        color: {c.on_accent}; font-weight: 600; }}
    QPushButton#primary:hover {{ background: {_mix(c.accent, c.text, 0.14)}; }}
    QPushButton#primary:focus {{ border: 2px solid {c.text}; }}
    QPushButton#primary:disabled {{ background: {c.line}; border-color: {c.line};
        color: {c.dim}; }}
    QPushButton#danger {{ background: {c.bad}; border: 1px solid {c.bad};
        color: {c.window}; font-weight: 600; }}
    QPushButton#flat {{ background: transparent; border: 1px solid transparent; padding: 6px; }}
    QPushButton#flat:hover {{ background: {c.hover}; }}
    QPushButton#flat:focus {{ border: 2px solid {c.accent}; padding: 5px; }}
    QPushButton#nav {{ background: transparent; border: 2px solid transparent;
        border-radius: 4px; padding: 0; }}
    QPushButton#nav:hover, QPushButton#nav:checked {{ background: {c.glide}; }}
    QPushButton#nav:focus {{ border: 2px solid {c.accent}; }}
    QPushButton#choice {{ text-align: left; background: {c.hover};
        border: 1px solid transparent; border-radius: 6px; padding: 0; }}
    QPushButton#choice:hover {{ background: {c.line}; }}
    QPushButton#choice:checked {{ background: {c.accent_soft}; border: 2px solid {c.accent}; }}
    QPushButton#choice:focus {{ border: 2px solid {c.text}; }}
    QLineEdit {{ background: {c.window}; border: 1px solid {c.line}; border-radius: 4px;
        padding: 7px 10px; selection-background-color: {c.accent};
        selection-color: {c.on_accent}; }}
    QLineEdit:focus {{ border: 2px solid {c.accent}; padding: 6px 9px; }}
    QPlainTextEdit {{ background: {c.card}; border: 1px solid {c.line}; border-radius: 8px;
        font-family: "Cascadia Mono", Consolas; font-size: 12px; padding: 8px; }}
    QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {c.track}; }}
    QSlider::sub-page:horizontal {{ height: 4px; border-radius: 2px; background: {c.accent}; }}
    QSlider::handle:horizontal {{ width: 20px; height: 20px; margin: -8px 0; border-radius: 10px;
        background: {c.accent}; }}
    QSlider {{ background: transparent; min-height: 24px; }}
    QSlider::sub-page:horizontal:disabled, QSlider::handle:horizontal:disabled {{
        background: {c.track}; }}
    QSlider::handle:horizontal:focus {{ border: 2px solid {c.text}; }}
    QRadioButton::indicator {{ width: 18px; height: 18px; border: 2px solid {c.track};
        border-radius: 11px; background: transparent; }}
    QRadioButton::indicator:hover {{ border-color: {c.accent}; }}
    QRadioButton::indicator:checked {{ width: 10px; height: 10px; border: 6px solid {c.accent};
        background: {c.on_accent}; }}
    QRadioButton::indicator:focus {{ border-color: {c.text}; }}
    QScrollBar:vertical {{ width: 10px; background: transparent; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {c.track}; border-radius: 3px; min-height: 36px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
        height: 0; background: transparent; }}
    QToolTip {{ background: {c.card}; color: {c.text}; border: 1px solid {c.line}; padding: 5px; }}
    QMenu {{ background: {c.card}; border: 1px solid {c.line}; padding: 5px; }}
    QMenu::item {{ padding: 7px 26px 7px 14px; border-radius: 5px; }}
    QMenu::item:selected {{ background: {c.hover}; }}
    QMenu::item:disabled {{ color: {c.dim}; }}
    """


def _mix(a: str, b: str, share: float) -> str:
    one, two = QColor(a), QColor(b)
    parts = zip(one.getRgb()[:3], two.getRgb()[:3], strict=True)
    return QColor(*(round(x * (1 - share) + y * share) for x, y in parts)).name()


class Theme(QObject):
    changed = Signal()

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self._app = app
        self.colors = LIGHT
        self.dark = self.mica = False
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda *_: self.apply())
        self._seen: object = None
        app.applicationStateChanged.connect(lambda *_: self._look_again())
        self.apply()

    def apply(self) -> None:
        dark = self.dark = QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        self.mica = frame.mica_wanted()
        self._seen = (frame.accents(), self.mica)
        c = self.colors = with_accent(DARK if dark else LIGHT, frame.accents(), dark)
        palette = QPalette()
        role = QPalette.ColorRole
        for target, value in (
            (role.Window, c.window), (role.Base, c.card), (role.Text, c.text),
            (role.WindowText, c.text), (role.PlaceholderText, c.dim), (role.Highlight, c.accent),
        ):  # fmt: skip
            palette.setColor(target, QColor(value))
        self._app.setPalette(palette)
        self._app.setStyleSheet(style(c, self.mica))
        self.changed.emit()

    def _look_again(self) -> None:
        """Windows tells Qt about dark mode, but not about the accent and transparency."""
        if self._seen != (frame.accents(), frame.mica_wanted()):
            self.apply()

    def without_mica(self) -> None:
        """Windows refused it, and a see-through window without it would be black."""
        self.mica = False
        self._app.setStyleSheet(style(self.colors))


_theme: Theme | None = None


def install(app: QApplication) -> Theme:
    global _theme
    _theme = Theme(app)
    return _theme


def current() -> Theme:
    assert _theme is not None
    return _theme
