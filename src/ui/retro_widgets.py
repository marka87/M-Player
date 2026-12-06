"""Retro display widgets: 7-segment time readout and LED spectrum, colored by the active theme."""

from __future__ import annotations

import random

from PySide6.QtCore import QRectF, QTimer, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QTransform
from PySide6.QtWidgets import QFrame, QHBoxLayout, QWidget

from src.ui import theme as themes

# One digit lives in a 50x100 box; unlit segments stay visible as faint "ghosts" like on real hardware.
_SEGS = {
    "a": (8, 0, 34, 10), "b": (40, 8, 10, 38), "c": (40, 54, 10, 38), "d": (8, 90, 34, 10),
    "e": (0, 54, 10, 38), "f": (0, 8, 10, 38), "g": (8, 45, 34, 10),
}
_DIGITS = {
    "0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd",
    "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg", "-": "g", " ": "",
}
_DIGIT_W, _COLON_W = 64, 22


def segment_width(text: str) -> int:
    return sum(_COLON_W if c == ":" else _DIGIT_W for c in text)


def _ghost(theme: themes.Theme) -> QColor:
    return QColor(*themes._mix(theme.bg, theme.text, 0.09))


def paint_segments(p: QPainter, rect, text: str, theme: themes.Theme) -> None:
    """Draw `text` (digits, '-', ' ', ':') as slanted 7-segment digits scaled to fit `rect`."""
    units_w, units_h = segment_width(text) + 8, 104
    scale = min(rect.width() / units_w, rect.height() / units_h)
    on, off = QColor(theme.text), _ghost(theme)

    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(rect.x() + 6 * scale, rect.y() + (rect.height() - units_h * scale) / 2 + 2 * scale)
    p.scale(scale, scale)
    p.setTransform(QTransform().shear(-0.12, 0) * p.transform())

    lit_rects, off_rects, x = [], [], 0
    for ch in text:
        if ch == ":":
            lit_rects += [QRectF(x + 4, 26, 10, 10), QRectF(x + 4, 64, 10, 10)]
            x += _COLON_W
            continue
        lit = _DIGITS.get(ch, "")
        for name, (sx, sy, w, h) in _SEGS.items():
            (lit_rects if name in lit else off_rects).append(QRectF(x + sx, sy, w, h))
        x += _DIGIT_W

    p.setPen(Qt.NoPen)
    p.setBrush(off)
    for r in off_rects:
        p.drawRoundedRect(r, 3, 3)
    if theme.glow:  # soft halo for VFD/LED
        halo = QColor(on)
        halo.setAlpha(55)
        p.setPen(QPen(halo, 7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        for r in lit_rects:
            p.drawRoundedRect(r, 3, 3)
        p.setPen(Qt.NoPen)
    else:  # reflective LCD: pixels cast a small shadow on the glass behind them
        shadow = QColor(theme.text)
        shadow.setAlpha(45)
        p.setBrush(shadow)
        for r in lit_rects:
            p.drawRoundedRect(r.translated(3, 4), 3, 3)
    p.setBrush(on)
    for r in lit_rects:
        p.drawRoundedRect(r, 3, 3)
    p.restore()


class SegmentDisplay(QWidget):
    def __init__(self, text: str = "00:00", parent=None):
        super().__init__(parent)
        self._text = text
        self.setMinimumSize(110, 40)

    def setText(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        paint_segments(p, self.rect(), self._text, themes.current())
        p.end()


class SpectrumBars(QWidget):
    """LED-style level bars. Decorative: QMediaPlayer gives us no audio samples, so levels are animated
    while playing and fall to zero when paused. shortcut: no real FFT, upgrade via QAudioBufferOutput if wanted."""

    COLS, ROWS = 14, 8

    def __init__(self, parent=None):
        super().__init__(parent)
        self.levels = [0] * self.COLS
        self.playing = False
        self.setMinimumSize(120, 40)
        self.timer = QTimer(self)
        self.timer.setInterval(90)
        self.timer.timeout.connect(self._tick)

    def setPlaying(self, playing: bool) -> None:
        self.playing = playing
        if not self.timer.isActive():
            self.timer.start()

    def _tick(self) -> None:
        for k in range(self.COLS):
            target = max(1, round(self.ROWS * random.random() ** (0.6 + k / 18))) if self.playing else 0
            self.levels[k] = target if target > self.levels[k] else max(0, self.levels[k] - 1)
        if not self.playing and not any(self.levels):
            self.timer.stop()
        self.update()

    def paintEvent(self, _event) -> None:
        t = themes.current()
        on, off, peak = QColor(t.text), _ghost(t), QColor(t.accent)
        p = QPainter(self)
        p.setPen(Qt.NoPen)
        gap = 2
        cw = (self.width() - gap * (self.COLS - 1)) / self.COLS
        ch = (self.height() - gap * (self.ROWS - 1)) / self.ROWS
        for c in range(self.COLS):
            for r in range(self.ROWS):
                lit = (self.ROWS - 1 - r) < self.levels[c]
                p.setBrush((peak if r < 2 else on) if lit else off)
                p.drawRect(QRectF(c * (cw + gap), r * (ch + gap), cw, ch))
        p.end()


class RetroDisplay(QFrame):
    """Glass panel in the player bar: segment clock + spectrum."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("retroDisplay")
        self.setFixedSize(300, 56)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(14)
        self.clock = SegmentDisplay("00:00")
        self.clock.setFixedWidth(120)
        self.spectrum = SpectrumBars()
        self.spectrum.setFixedWidth(130)
        layout.addWidget(self.clock)
        layout.addWidget(self.spectrum)
        self.refresh_theme()

    def refresh_theme(self) -> None:
        self.setVisible(themes.current().id != "classic")
        self.update()
