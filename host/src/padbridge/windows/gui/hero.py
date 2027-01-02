"""The large card on the Devices page: a drawing of this PC and the device, and what to do."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QVBoxLayout, QWidget

from padbridge.gui.state import HostState
from padbridge.gui.text import display_status
from padbridge.windows.gui import theme
from padbridge.windows.gui import widgets as w

EXTENDED, MIRRORED, APART, BROKEN = "extended", "mirrored", "apart", "broken"
STACKED = 560  # narrower than this, the text goes below the drawing


@dataclass(frozen=True)
class View:
    title: str
    detail: str
    scene: str = APART
    route: str = ""
    facts: tuple[str, ...] = ()
    action: str = ""  # start, disconnect, connect, or pair
    device: str | None = None  # the key ID for the action


def view(state: HostState) -> View:
    snapshot = state.snapshot or {}
    title, detail = display_status(state.snapshot, state.active)
    detail = detail[:1].upper() + detail[1:]
    if state.snapshot is None:
        if state.active:
            return View(title, detail)
        return View(title, "Devices cannot connect until you start it", action="start")
    components = snapshot.get("components") or {}
    session = snapshot.get("session")
    bad = (components.get("display") or {}).get("state") in ("failed", "degraded")
    if session:
        route = session.get("route") or "usb"
        facts = ["Wi-Fi" if route == "wireless" else "USB"]
        if session.get("rtt_ms") is not None:
            facts.append(f"{session['rtt_ms']:.0f} ms delay")
        mirrored = (snapshot.get("mirror") or {}).get("state") in ("starting", "showing")
        made = (components.get("encoder") or {}).get("detail") or ""
        if (rate := re.match(r"([\d.]+) fps", made)) and not bad and not mirrored:
            facts.append(f"{float(rate[1]):.0f} pictures per second")
        scene = MIRRORED if mirrored else BROKEN if bad else EXTENDED
        return View(title, detail, scene, route, tuple(facts), "disconnect", session.get("key_id"))
    if bad:
        return View(title, detail, BROKEN)
    if not state.known:
        return View("Connect your first device",
                    "Open Konkatter on it, then pair it with a cable or over Wi-Fi",
                    action="pair")  # fmt: skip
    last = max(state.known, key=lambda d: d.get("last_seen") or "")
    name = last.get("name") or "your device"
    if not last.get("device_id"):  # an old pairing that cannot be called over
        return View(title, f"Open Konkatter on {name} to use it as a screen")
    return View(title, f"Open Konkatter on {name}, then connect", action="connect",
                device=last["key_id"])  # fmt: skip


class Scene(QWidget):
    """This PC and the device side by side. One picture runs across both while the device is
    a part of the desktop; a mirrored device shows its own picture on both."""

    def __init__(self) -> None:
        super().__init__()
        self._scene, self._route = APART, ""
        self.setFixedSize(248, 144)
        theme.current().changed.connect(self.update)

    def show_scene(self, scene: str, route: str) -> None:
        if (scene, route) != (self._scene, self._route):
            self._scene, self._route = scene, route
            self.update()

    def paintEvent(self, _event: Any) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = theme.current().colors
        pc, tablet = QRectF(8, 14, 142, 92), QRectF(168, 46, 72, 78)
        on = self._scene in (EXTENDED, MIRRORED)
        both = pc.united(tablet)
        self._screen(painter, pc, both if self._scene != MIRRORED else pc, 8, True)
        foot = QPainterPath()  # the laptop's keyboard, seen from the front
        foot.moveTo(0, 110)
        foot.lineTo(158, 110)
        foot.quadTo(156, 119, 146, 119)
        foot.lineTo(12, 119)
        foot.quadTo(2, 119, 0, 110)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(c.track))
        painter.drawPath(foot)
        self._screen(painter, tablet, both if self._scene != MIRRORED else tablet, 9, on)
        if self._scene == BROKEN:
            self._mark(painter, tablet.center(), c.bad)
        if on:
            self._link(painter, c.accent)

    def _screen(
        self, painter: QPainter, frame: QRectF, picture: QRectF, radius: float, lit: bool
    ) -> None:
        c = theme.current().colors
        shape = QPainterPath()
        shape.addRoundedRect(frame, radius, radius)
        if not lit:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(c.track), 2, Qt.PenStyle.DashLine))
            painter.drawPath(shape)
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#111317"))
        painter.drawPath(shape)
        inside = QPainterPath()
        inside.addRoundedRect(frame.adjusted(4, 4, -4, -4), radius - 3, radius - 3)
        painter.save()
        painter.setClipPath(inside)
        self._wallpaper(painter, picture)
        painter.restore()

    def _wallpaper(self, painter: QPainter, area: QRectF) -> None:
        """Hills in the accent colour, drawn across ``area``."""
        accent = QColor(theme.current().colors.accent)
        hue, strength = max(accent.hueF(), 0.0), min(accent.hslSaturationF(), 0.85)

        def shade(light: float, turn: float = 0.0) -> QColor:
            return QColor.fromHslF((hue + turn) % 1.0, strength, light)

        sky = QLinearGradient(area.topLeft(), area.bottomRight())
        sky.setColorAt(0, shade(0.80, -0.04))
        sky.setColorAt(1, shade(0.58, 0.05))
        painter.fillRect(area, sky)
        x, y, wide, high = area.x(), area.y(), area.width(), area.height()
        for top, bend, light, turn in (
            (0.50, -0.34, 0.50, 0.02), (0.66, 0.26, 0.38, 0.04), (0.84, -0.20, 0.26, 0.06),
        ):  # fmt: skip
            hill = QPainterPath(QPointF(x, y + high * top))
            hill.cubicTo(
                QPointF(x + wide * 0.35, y + high * (top + bend)),
                QPointF(x + wide * 0.65, y + high * (top - bend)),
                QPointF(x + wide, y + high * (top + bend * 0.3)),
            )
            hill.lineTo(x + wide, y + high)
            hill.lineTo(x, y + high)
            painter.fillPath(hill, shade(light, turn))

    def _link(self, painter: QPainter, color: str) -> None:
        pen = QPen(QColor(color), 2.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self._route == "wireless":
            for size in (8, 18, 28):
                painter.drawArc(QRectF(188 - size / 2, 30 - size / 2, size, size), 45 * 16, 90 * 16)
        else:
            cable = QPainterPath(QPointF(158, 115))
            cable.cubicTo(QPointF(176, 115), QPointF(160, 138), QPointF(184, 138))
            cable.quadTo(QPointF(204, 138), QPointF(204, 126))
            painter.drawPath(cable)

    def _mark(self, painter: QPainter, at: QPointF, color: str) -> None:
        pen = QPen(QColor(color), 3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(at + QPointF(-8, -8), at + QPointF(8, 8))
        painter.drawLine(at + QPointF(8, -8), at + QPointF(-8, 8))


class Hero(w.Card):
    def __init__(self, act: Callable[[str, str | None], object]) -> None:
        """``act`` gets the chosen action and the key ID of the device it is for."""
        self._view: View | None = None
        self._scene = Scene()
        self._title, self._detail = w.label("", "hero", wrap=True), w.label("", "", wrap=True)
        self._facts = QHBoxLayout(spacing=8)
        self._buttons = {
            "start": [w.button("Start Konkatter", lambda: act("start", None), "primary")],
            "disconnect": [w.button("Disconnect", lambda: self._for_device(act, "disconnect"))],
            "connect": [w.button("Connect", lambda: self._for_device(act, "connect"), "primary")],
            "pair": [
                w.button("Pair over USB", lambda: act("pair_usb", None), "primary"),
                w.button("Pair over Wi-Fi", lambda: act("pair", None)),
            ],
        }
        self._spinner = w.Spinner(24)
        body = QWidget()
        self._line = QBoxLayout(QBoxLayout.Direction.LeftToRight, body)
        self._line.setContentsMargins(24, 24, 24, 24)
        self._line.setSpacing(24)
        texts = QVBoxLayout(spacing=4)
        texts.addStretch(1)
        texts.addWidget(self._title)
        texts.addWidget(self._detail)
        self._chips = QWidget()
        self._chips.setLayout(self._facts)
        self._facts.setContentsMargins(0, 8, 0, 0)
        texts.addWidget(self._chips)
        actions = QHBoxLayout(spacing=8)
        actions.setContentsMargins(0, 12, 0, 0)
        for made in self._buttons.values():
            for button in made:
                actions.addWidget(button)
        actions.addWidget(self._spinner)
        actions.addStretch(1)
        texts.addLayout(actions)
        texts.addStretch(1)
        self._line.addWidget(self._scene, 0, Qt.AlignmentFlag.AlignVCenter)
        self._line.addLayout(texts, 1)
        super().__init__(body)

    def _for_device(self, act: Callable[[str, str | None], object], action: str) -> None:
        if self._view is not None:
            act(action, self._view.device)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        way = QBoxLayout.Direction
        self._line.setDirection(way.TopToBottom if self.width() < STACKED else way.LeftToRight)

    def show_view(self, shown: View, busy: bool) -> None:
        for action, buttons in self._buttons.items():
            for button in buttons:
                button.setVisible(action == shown.action and not busy)
        self._spinner.setVisible(busy)
        old, self._view = self._view, shown
        if shown == old:
            return
        self._title.setText(shown.title)
        self._detail.setText(shown.detail)
        self._scene.show_scene(shown.scene, shown.route)
        if old is None or len(old.facts) != len(shown.facts):
            while (item := self._facts.takeAt(0)) is not None:
                if (widget := item.widget()) is not None:
                    widget.hide()
                    widget.deleteLater()
            for _ in shown.facts:
                self._facts.addWidget(w.label("", "chip"))
            self._facts.addStretch(1)
        for index, fact in enumerate(shown.facts):
            self._facts.itemAt(index).widget().setText(fact)
        self._chips.setVisible(bool(shown.facts))
