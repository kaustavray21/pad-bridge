"""The window's building blocks: cards of rows, switches, glyphs, choices, and toasts."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QEvent,
    QPoint,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from padbridge.windows.gui import frame, theme

TABLET, SCREEN, SPEAKER, SETTINGS, PULSE = "\ue70a", "\ue7f4", "\ue767", "\ue713", "\ue9d9"
TRASH, BLUETOOTH, SOUND_CARD, USB, WIFI = "\ue74d", "\ue702", "\ue7f5", "\ue88e", "\ue701"
LINK, PLAY, SHIELD, PHONE, DOWNLOAD = "\ue71b", "\ue768", "\ue83d", "\ue8ea", "\ue896"
SEARCH, DOCUMENT, RENAME, POWER, CHECK = "\ue721", "\ue8a5", "\ue8ac", "\ue7e8", "\ue73e"
MONITOR_ADD, MUTE, COPY, PRIMARY = "\ue78b", "\ue74f", "\ue8c8", "primary"


def label(text: str = "", kind: str = "", *, wrap: bool = False) -> QLabel:
    made = QLabel(text, objectName=kind, wordWrap=wrap)
    made.setTextFormat(Qt.TextFormat.PlainText)  # names come from other devices
    return made


def _whole(text: str) -> str:
    return text.replace("Wi-Fi", "Wi\u2011Fi")  # a hyphen that does not end a line


def button(text: str, handler: Callable[[], Any], kind: str = "") -> QPushButton:
    made = QPushButton(text, objectName=kind)
    made.setAutoDefault(False)
    made.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # so a ring means the keyboard is used
    made.clicked.connect(lambda *_: handler())
    return made


class Glyph(QWidget):
    """An icon of Windows' own icon font."""

    def __init__(self, glyph: str, size: int = 20, color: str = "text", box: int = 0) -> None:
        super().__init__()
        self._glyph, self._color, self._font = glyph, color, QFont(theme.GLYPH_FONTS)
        self._font.setPixelSize(size)
        self.setFixedSize(box or size + 4, box or size + 4)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        theme.current().changed.connect(self.update)

    def set(self, glyph: str, color: str = "text") -> None:
        if (glyph, color) != (self._glyph, self._color):
            self._glyph, self._color = glyph, color
            self.update()

    def paintEvent(self, _event: Any) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(self._font)
        painter.setPen(QColor(getattr(theme.current().colors, self._color)))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._glyph)


class Marker(QWidget):
    """The bar beside the open page's name. It slides there from the last one."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.resize(3, 16)
        self._move = QPropertyAnimation(self, b"pos", self)
        self._move.setDuration(160)
        self._move.setEasingCurve(QEasingCurve.Type.OutCubic)
        theme.current().changed.connect(self.update)

    def go(self, target: QWidget, *, slide: bool) -> None:
        place = target.pos() + QPoint(0, (target.height() - self.height()) // 2)
        self._move.stop()
        if slide and self.isVisible() and frame.animations():
            self._move.setStartValue(self.pos())
            self._move.setEndValue(place)
            self._move.start()
        else:
            self.move(place)
        self.raise_()

    def paintEvent(self, _event: Any) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.current().colors.accent))
        painter.drawRoundedRect(self.rect(), 1.5, 1.5)


class Elided(QLabel):
    """One line that ends in "…" when there is no room for it."""

    def __init__(self, kind: str = "") -> None:
        super().__init__(objectName=kind)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self._whole = ""

    def say(self, text: str) -> None:
        if text != self._whole:
            self._whole = text
            self.setAccessibleName(text)
            self._fit()

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        end = Qt.TextElideMode.ElideRight
        shown = self.fontMetrics().elidedText(self._whole, end, self.width())
        self.setText(shown)
        self.setToolTip(self._whole if shown != self._whole else "")


class Badge(Glyph):
    """A glyph on a round tint."""

    def __init__(self, glyph: str, box: int = 40, color: str = "accent") -> None:
        super().__init__(glyph, box // 2, color, box)

    def paintEvent(self, event: Any) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        tint = QColor(getattr(theme.current().colors, self._color))
        tint.setAlpha(38)
        painter.setBrush(tint)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(self.rect())
        painter.end()
        super().paintEvent(event)


class Dot(QWidget):
    def __init__(self, color: str = "dim") -> None:
        super().__init__()
        self._color = color
        self.setFixedSize(12, 12)
        theme.current().changed.connect(self.update)

    def set(self, color: str) -> None:
        if color != self._color:
            self._color = color
            self.update()

    def paintEvent(self, _event: Any) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(getattr(theme.current().colors, self._color)))
        painter.drawEllipse(QRectF(1.5, 1.5, 9, 9))


class Spinner(QWidget):
    def __init__(self, size: int = 18) -> None:
        super().__init__()
        self.setFixedSize(size, size)
        self._angle = 0
        self._timer = QTimer(self, interval=30)
        self._timer.timeout.connect(self._turn)

    def _turn(self) -> None:
        self._angle = (self._angle - 11) % 360
        self.update()

    def showEvent(self, _event: Any) -> None:
        self._timer.start()

    def hideEvent(self, _event: Any) -> None:
        self._timer.stop()

    def paintEvent(self, _event: Any) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(theme.current().colors.accent), 2.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawArc(QRectF(self.rect()).adjusted(2, 2, -2, -2), self._angle * 16, 250 * 16)


class Switch(QAbstractButton):
    """``flipped`` is only sent when the user does it, not when the state is shown."""

    flipped = Signal(bool)

    def __init__(self, name: str) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(46, 26)
        self._at = 0.0
        self._move = QPropertyAnimation(self, b"at", self)
        self._move.setDuration(130)
        self._move.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._slide)
        self.clicked.connect(self.flipped)
        theme.current().changed.connect(self.update)

    def show_on(self, on: bool) -> None:
        self.setChecked(on)

    def _slide(self, on: bool) -> None:
        self._move.stop()
        if not self.isVisible() or not frame.animations():
            self._set_at(1.0 if on else 0.0)
            return
        self._move.setStartValue(self._at)
        self._move.setEndValue(1.0 if on else 0.0)
        self._move.start()

    def _get_at(self) -> float:
        return self._at

    def _set_at(self, value: float) -> None:
        self._at = value
        self.update()

    at = Property(float, _get_at, _set_at)

    def sizeHint(self) -> QSize:
        return QSize(46, 26)

    def paintEvent(self, _event: Any) -> None:
        c = theme.current().colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(1.0 if self.isEnabled() else 0.45)
        track = QRectF(3, 3, 40, 20)
        on = self.isChecked()
        painter.setPen(QPen(QColor(c.accent if on else c.track), 1.5))
        painter.setBrush(QColor(c.accent if on else c.card))
        painter.drawRoundedRect(track, 10, 10)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(c.on_accent if on else c.track))
        painter.drawEllipse(QRectF(6.5 + 20 * self._at, 6.5, 13, 13))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(c.text), 1.5))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 12, 12)


class Row(QWidget):
    """Icon, title, explanation, and what can be done with it."""

    def __init__(
        self, title: str, detail: str = "", *actions: QWidget, icon: QWidget | None = None
    ) -> None:
        super().__init__()
        self.title = label(title, wrap=True)
        self.detail = label(detail, "dim", wrap=True)
        self.detail.setVisible(bool(detail))
        texts = QVBoxLayout(spacing=0)
        texts.setContentsMargins(0, 0, 0, 0)
        texts.addWidget(self.title)
        texts.addWidget(self.detail)
        line = QHBoxLayout(self)
        line.setContentsMargins(16, 12, 16, 12)
        line.setSpacing(16)
        if icon is not None:
            line.addWidget(icon)
        line.addLayout(texts, 1)
        for action in actions:
            line.addWidget(action)

    def say(self, title: str, detail: str) -> None:
        self.title.setText(title)
        self.set_detail(detail)

    def set_detail(self, detail: str) -> None:
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))


class Card(QFrame):
    def __init__(self, *rows: QWidget) -> None:
        super().__init__(objectName="card")
        self._box = QVBoxLayout(self)
        self._box.setContentsMargins(0, 0, 0, 0)
        self._box.setSpacing(0)
        self.set_rows(rows)

    def set_rows(self, rows: Sequence[QWidget]) -> None:
        while (item := self._box.takeAt(0)) is not None:
            if (widget := item.widget()) is not None and widget not in rows:
                widget.hide()
                widget.deleteLater()
        for index, row in enumerate(rows):
            if index:
                line = QFrame(objectName="line")
                line.setFixedHeight(1)
                self._box.addWidget(line)
            self._box.addWidget(row)


class Page(QScrollArea):
    """A scrolling page; its groups stay readable on wide windows."""

    def __init__(self, title: str) -> None:
        super().__init__(widgetResizable=True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        body = QWidget(objectName="page")
        outer = QHBoxLayout(body)
        outer.setContentsMargins(24, 24, 24, 24)
        column = QWidget()
        column.setMaximumWidth(840)
        column.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.box = QVBoxLayout(column)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(8)
        outer.addStretch(1)
        upright = QVBoxLayout()
        upright.addWidget(column)
        upright.addStretch(1)
        outer.addLayout(upright, 1000)
        outer.addStretch(1)
        self.box.addWidget(label(title, "title"))
        self.setWidget(body)
        body.installEventFilter(self)

    def appear(self) -> None:
        """Fades in, as an answer to choosing the page."""
        if not self.isVisible() or not frame.animations():
            return
        body = self.widget()
        effect = QGraphicsOpacityEffect(body)
        body.setGraphicsEffect(effect)
        fade = QPropertyAnimation(effect, b"opacity", effect)
        fade.setDuration(150)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.Type.OutCubic)

        def done() -> None:  # the effect costs time at every repaint
            if body.graphicsEffect() is effect:
                body.setGraphicsEffect(None)

        fade.finished.connect(done, Qt.ConnectionType.QueuedConnection)
        fade.start()

    def eventFilter(self, body: Any, event: Any) -> bool:
        if event.type() == QEvent.Type.LayoutRequest:
            self._make_room()
        return super().eventFilter(body, event)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._make_room()

    def _make_room(self) -> None:
        """A scroll area does not ask how high wrapped texts get at its width."""
        body = self.widget()
        body.setMinimumHeight(body.layout().heightForWidth(self.viewport().width()))

    def group(
        self,
        title: str,
        *widgets: QWidget,
        beside: QWidget | None = None,
        action: QWidget | None = None,
    ) -> QWidget:
        whole = QWidget()
        box = QVBoxLayout(whole)
        box.setContentsMargins(0, 16, 0, 0)
        box.setSpacing(8)
        head = QHBoxLayout(spacing=12)
        head.addWidget(label(title, "group"))
        if beside is not None:
            head.addWidget(beside)
        head.addStretch(1)
        if action is not None:
            head.addWidget(action)
        box.addLayout(head)
        for widget in widgets:
            box.addWidget(widget)
        self.box.addWidget(whole)
        return whole


class ChoiceButton(QPushButton):
    """A setting that can be chosen; the highlight glides in."""

    def __init__(self) -> None:
        super().__init__(objectName="choice", checkable=True)
        self._lit = 0.0
        self._glide = QPropertyAnimation(self, b"lit", self)
        self._glide.setDuration(140)
        self.toggled.connect(self._change)
        theme.current().changed.connect(self.update)

    def _change(self, on: bool) -> None:
        self._glide.stop()
        if not self.isVisible() or not frame.animations():
            self._set_lit(float(on))
            return
        self._glide.setStartValue(self._lit)
        self._glide.setEndValue(float(on))
        self._glide.start()

    def _get_lit(self) -> float:
        return self._lit

    def _set_lit(self, value: float) -> None:
        self._lit = value
        self.update()

    lit = Property(float, _get_lit, _set_lit)

    def enterEvent(self, event: Any) -> None:
        super().enterEvent(event)
        self.update()

    def paintEvent(self, _event: Any) -> None:
        c = theme.current().colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(1.0 if self.isEnabled() else 0.5)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        painter.setPen(Qt.PenStyle.NoPen)
        over = self.underMouse() and self.isEnabled()
        painter.setBrush(QColor(theme.mix(c.line if over else c.hover, c.accent_soft, self._lit)))
        painter.drawRoundedRect(box, 6, 6)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self._lit:
            line = QColor(c.accent)
            line.setAlphaF(self._lit)
            painter.setPen(QPen(line, 2))
            painter.drawRoundedRect(box, 6, 6)
        if self.hasFocus():
            painter.setPen(QPen(QColor(c.text), 2))
            painter.drawRoundedRect(box, 6, 6)


class Choices(QWidget):
    """One of a few settings, all visible with their explanations."""

    picked = Signal(int)

    def __init__(self, columns: int = 2) -> None:
        super().__init__()
        self._columns, self._shown = columns, ()
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(16, 16, 16, 16)
        self._grid.setSpacing(8)
        self._group = QButtonGroup(self, exclusive=True)
        self._group.idClicked.connect(self.picked)

    def show_choices(self, choices: Sequence[tuple[str, str]], selected: int) -> None:
        if tuple(choices) != self._shown:
            self._shown = tuple(choices)
            for old in self._group.buttons():
                self._group.removeButton(old)
                self._grid.removeWidget(old)
                old.deleteLater()
            for index, (name, detail) in enumerate(choices):
                made = ChoiceButton()
                made.setAccessibleName(f"{name}. {detail}")
                made.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                made.setCursor(Qt.CursorShape.PointingHandCursor)
                box = QVBoxLayout(made)
                box.setContentsMargins(12, 12, 12, 12)
                box.setSpacing(0)
                heading, text = label(name, "group"), label(_whole(detail), "dim", wrap=True)
                for part in (heading, text):
                    part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                    box.addWidget(part)
                box.addStretch(1)
                made.setMinimumHeight(68)
                made.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                self._group.addButton(made, index)
                self._grid.addWidget(made, index // self._columns, index % self._columns)
        self._group.button(selected).setChecked(True)


class Toast(QFrame):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent, objectName="toast")
        box = QHBoxLayout(self)
        box.setContentsMargins(16, 12, 16, 12)
        self._text = label(wrap=True)
        box.addWidget(self._text)
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def say(self, text: str) -> None:
        self._text.setText(text)
        self.show()
        self.raise_()
        self.place()
        self._timer.start(3000 + 45 * len(text))

    def place(self) -> None:
        parent = self.parentWidget()
        self._text.setMinimumWidth(0)
        wide = self._text.fontMetrics().horizontalAdvance(self._text.text()) + 8
        self._text.setFixedWidth(min(wide, max(200, parent.width() - 100)))
        self.adjustSize()
        left = (parent.width() - self.width()) // 2
        self.move(left, parent.height() - self.height() - 24)


def ask(parent: QWidget, title: str, text: str, action: str, kind: str = "danger") -> bool:
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setMinimumWidth(400)
    box = QVBoxLayout(dialog)
    box.setContentsMargins(24, 24, 24, 24)
    box.setSpacing(12)
    box.addWidget(label(title, "hero", wrap=True))
    box.addWidget(label(text, wrap=True))
    box.addSpacing(10)
    line = QHBoxLayout(spacing=10)
    line.addStretch(1)
    cancel = button("Cancel", dialog.reject)
    line.addWidget(cancel)
    line.addWidget(button(action, dialog.accept, kind))
    box.addLayout(line)
    cancel.setFocus()
    return dialog.exec() == QDialog.DialogCode.Accepted
