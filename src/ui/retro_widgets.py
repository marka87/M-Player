"""Retro display widgets: 7-segment time readout and LED spectrum, colored by the active theme."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPen,
    QRadialGradient,
    QTransform,
)
from PySide6.QtWidgets import (
    QDial,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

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




def _theme_font(size: int, bold: bool = True) -> QFont:
    font = QFont(themes.current().font.split(",")[0].strip().strip('"'))
    font.setPixelSize(size)
    font.setBold(bold)
    return font


class LedText(QWidget):
    """Text printed on the display glass: lit in the theme color, or as a faint ghost when off."""

    def __init__(self, text: str = "", size: int = 11, lit: bool = True, dim: bool = False, align=Qt.AlignLeft, parent=None):
        super().__init__(parent)
        self._text, self._size, self._lit, self._dim, self._align = text, size, lit, dim, align
        self.setMinimumHeight(size + 6)

    def setText(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self.update()

    def setLit(self, lit: bool) -> None:
        if lit != self._lit:
            self._lit = lit
            self.update()

    def sizeHint(self) -> QSize:
        return QSize(int(QFontMetricsF(_theme_font(self._size)).horizontalAdvance(self._text)) + 4, self._size + 6)

    def paintEvent(self, _event) -> None:
        t = themes.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setFont(_theme_font(self._size))
        color = QColor(t.dim if self._dim else t.text) if self._lit else _ghost(t)
        if self._lit and t.glow:
            halo = QColor(color)
            halo.setAlpha(70)
            p.setPen(halo)
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                p.drawText(self.rect().translated(dx, dy), self._align | Qt.AlignVCenter, self._text)
        p.setPen(color)
        p.drawText(self.rect(), self._align | Qt.AlignVCenter, self._text)
        p.end()


class MarqueeText(QWidget):
    """Large dot-matrix title that scrolls when it does not fit."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text, self._offset = "", 0.0
        self.setMinimumHeight(46)
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._step)

    def setText(self, text: str) -> None:
        self._text, self._offset = text.upper(), 0.0
        self.update()
        self.timer.start()

    def _step(self) -> None:
        width = QFontMetricsF(_theme_font(32)).horizontalAdvance(self._text)
        if width <= self.width():
            self._offset = 0.0
            self.timer.stop()
        else:
            self._offset = (self._offset + 1.5) % (width + 120)
        self.update()

    def paintEvent(self, _event) -> None:
        t = themes.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.TextAntialiasing)
        font = _theme_font(32)
        p.setFont(font)
        width = QFontMetricsF(font).horizontalAdvance(self._text)
        on = QColor(t.text)
        for start in ((-self._offset, width + 120 - self._offset) if width > self.width() else (0,)):
            rect = QRectF(start, 0, width + 4, self.height())
            if t.glow:
                halo = QColor(on)
                halo.setAlpha(60)
                p.setPen(halo)
                for dx, dy in ((-1.5, 0), (1.5, 0), (0, -1.5), (0, 1.5)):
                    p.drawText(rect.translated(dx, dy), Qt.AlignLeft | Qt.AlignVCenter, self._text)
            else:
                shadow = QColor(t.text)
                shadow.setAlpha(45)
                p.setPen(shadow)
                p.drawText(rect.translated(2, 3), Qt.AlignLeft | Qt.AlignVCenter, self._text)
            p.setPen(on)
            p.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter, self._text)
        # Dot-matrix grid: thin lines in the glass color split the glyphs into pixels.
        grid = QColor(t.bg)
        grid.setAlpha(150 if t.glow else 90)
        p.setPen(QPen(grid, 1))
        for x in range(0, self.width(), 3):
            p.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), 3):
            p.drawLine(0, y, self.width(), y)
        p.end()


class LedBar(QWidget):
    """Row of LED cells showing a 0..1 value; clicking emits the clicked fraction (used for seeking)."""

    clicked = Signal(float)

    def __init__(self, cells: int, height: int = 9, peak_from: int | None = None, parent=None):
        super().__init__(parent)
        self.cells, self.peak_from, self.value = cells, peak_from, 0.0
        self.setFixedHeight(height)

    def setValue(self, value: float) -> None:
        value = min(1.0, max(0.0, value))
        if round(value * self.cells) != round(self.value * self.cells):
            self.value = value
            self.update()
        self.value = value

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.width() > 0:
            self.clicked.emit(min(1.0, max(0.0, event.position().x() / self.width())))

    def paintEvent(self, _event) -> None:
        t = themes.current()
        p = QPainter(self)
        p.setPen(Qt.NoPen)
        gap = 3 if self.cells <= 60 else 2
        cw = (self.width() - gap * (self.cells - 1)) / self.cells
        lit = round(self.value * self.cells)
        for i in range(self.cells):
            if i < lit:
                p.setBrush(QColor(t.accent if self.peak_from is not None and i >= self.peak_from else t.text))
            else:
                p.setBrush(_ghost(t))
            p.drawRect(QRectF(i * (cw + gap), 0, cw, self.height()))
        p.end()


class SpectrumBars(QWidget):
    """LED-style spectrum: setTargets() feeds real band levels (0..1), the timer adds LED-style fall-off."""

    def __init__(self, cols: int = 16, rows: int = 12, parent=None):
        super().__init__(parent)
        self.cols, self.rows = cols, rows
        self.levels = [0] * cols
        self.targets = [0.0] * cols
        self.playing = False
        self.setMinimumSize(120, 40)
        self.timer = QTimer(self)
        self.timer.setInterval(90)
        self.timer.timeout.connect(self._tick)

    def setPlaying(self, playing: bool) -> None:
        self.playing = playing
        if not self.timer.isActive():
            self.timer.start()

    def setTargets(self, targets: list[float]) -> None:
        self.targets = list(targets)[: self.cols] + [0.0] * max(0, self.cols - len(targets))
        if not self.timer.isActive():
            self.timer.start()

    def _tick(self) -> None:
        for k in range(self.cols):
            target = round(self.rows * self.targets[k]) if self.playing else 0
            self.levels[k] = target if target > self.levels[k] else max(0, self.levels[k] - 1)
        if not self.playing and not any(self.levels):
            self.timer.stop()
        self.update()

    def paintEvent(self, _event) -> None:
        t = themes.current()
        on, off, peak = QColor(t.text), _ghost(t), QColor(t.accent)
        p = QPainter(self)
        p.setPen(Qt.NoPen)
        gap = 3
        cw = (self.width() - gap * (self.cols - 1)) / self.cols
        ch = (self.height() - 2 * (self.rows - 1)) / self.rows
        for c in range(self.cols):
            for r in range(self.rows):
                lit = (self.rows - 1 - r) < self.levels[c]
                p.setBrush((peak if r < max(2, self.rows // 4) else on) if lit else off)
                p.drawRect(QRectF(c * (cw + gap), r * (ch + 2), cw, ch))
        p.end()


class Knob(QDial):
    """Rotary volume knob: QDial behavior (drag, wheel, keys) with a hardware look."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRange(0, 100)
        self.setFixedSize(58, 58)
        self.setCursor(Qt.SizeVerCursor)

    def paintEvent(self, _event) -> None:
        t = themes.current()
        hw = themes.hardware(t)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(3, 3, self.width() - 6, self.height() - 6)
        grad = QRadialGradient(r.center() - QPointF(6, 8), r.width() * 0.7)
        grad.setColorAt(0, QColor(hw["key_top"]))
        grad.setColorAt(1, QColor(hw["key_bottom"]))
        p.setPen(QPen(QColor(hw["key_edge"]), 2))
        p.setBrush(grad)
        p.drawEllipse(r)
        # Indicator mark: -135° (0 %) .. +135° (100 %), measured from 12 o'clock.
        p.translate(r.center())
        p.rotate(-135 + 270 * (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum()))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(hw["key_on"]))
        p.drawRoundedRect(QRectF(-2, -r.height() / 2 + 5, 4, 12), 2, 2)
        p.end()


class RetroConsole(QWidget):
    """Front panel of the retro layout: display glass on top, transport keys + search + volume below."""

    prevClicked = Signal()
    playClicked = Signal()
    stopClicked = Signal()
    nextClicked = Signal()
    shuffleClicked = Signal()
    repeatClicked = Signal()
    miniClicked = Signal()
    downloadClicked = Signal()
    eqClicked = Signal()
    seekRequested = Signal(float)
    searchChanged = Signal(str)
    volumeChanged = Signal(int)

    def __init__(self, tr, parent=None):
        super().__init__(parent)
        self.tr = tr
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # --- display glass
        panel = QFrame()
        panel.setObjectName("retroPanel")
        grid = QHBoxLayout(panel)
        grid.setContentsMargins(22, 14, 22, 14)
        grid.setSpacing(26)

        left = QVBoxLayout()
        left.setSpacing(4)
        ind = QHBoxLayout()
        ind.setSpacing(12)
        self.ind_play, self.ind_pause = LedText("▶ PLAY", 11, lit=False), LedText("❚❚ PAUSE", 11, lit=False)
        self.ind_shuffle, self.ind_repeat = LedText("SHUFFLE", 11, lit=False), LedText("REPEAT", 11, lit=False)
        for w in (self.ind_play, self.ind_pause, self.ind_shuffle, self.ind_repeat):
            ind.addWidget(w)
        ind.addStretch()
        left.addLayout(ind)
        self.clock = SegmentDisplay("00:00")
        self.clock.setFixedSize(250, 84)
        left.addWidget(self.clock)
        info = QHBoxLayout()
        info.setSpacing(10)
        info.addWidget(LedText("TRACK", 11))
        self.track_no = SegmentDisplay("--")
        self.track_no.setMinimumSize(30, 22)
        self.track_no.setFixedSize(40, 22)
        info.addWidget(self.track_no)
        self.ind_format = LedText("MP3", 11, lit=False)
        self.ind_bitrate = LedText("320k", 11, lit=False)
        self.ind_stereo = LedText("STEREO", 11, lit=False)
        for w in (self.ind_format, self.ind_bitrate, self.ind_stereo):
            info.addWidget(w)
        info.addStretch()
        left.addLayout(info)
        grid.addLayout(left, 0)

        mid = QVBoxLayout()
        mid.setSpacing(4)
        self.marquee = MarqueeText()
        mid.addWidget(self.marquee)
        self.sub = LedText("", 13, dim=True)
        mid.addWidget(self.sub)
        mid.addSpacing(8)
        self.seek = LedBar(48, 10)
        self.seek.setCursor(Qt.PointingHandCursor)
        self.seek.clicked.connect(self.seekRequested)
        mid.addWidget(self.seek)
        times = QHBoxLayout()
        self.pos_lbl, self.len_lbl = LedText("00:00", 11, dim=True), LedText("00:00", 11, dim=True, align=Qt.AlignRight)
        times.addWidget(self.pos_lbl)
        times.addStretch()
        times.addWidget(self.len_lbl)
        mid.addLayout(times)
        mid.addStretch()
        grid.addLayout(mid, 1)

        right = QVBoxLayout()
        right.setSpacing(6)
        self.spectrum = SpectrumBars(16, 12)
        self.spectrum.setFixedSize(300, 104)
        right.addWidget(self.spectrum)
        self.vu = []
        for ch in ("L", "R"):
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(LedText(ch, 10, dim=True))
            bar = LedBar(24, 7, peak_from=19)
            row.addWidget(bar, 1)
            self.vu.append(bar)
            right.addLayout(row)
        grid.addLayout(right, 0)
        root.addWidget(panel)

        # --- control strip
        strip = QHBoxLayout()
        strip.setSpacing(10)
        self.keys = {}
        for key, label, tip, signal in (
            ("prev", "|◀◀", "player_prev", self.prevClicked), ("play", "▶ ❚❚", "player_play", self.playClicked),
            ("stop", "■", None, self.stopClicked), ("next", "▶▶|", "player_next", self.nextClicked),
            ("shuffle", "SHUFFLE", "player_shuffle", self.shuffleClicked), ("repeat", "REPEAT", "player_repeat", self.repeatClicked),
            ("eq", "EQ", "eq_title", self.eqClicked), ("mini", "MINI", None, self.miniClicked), ("dl", "⤓ SAVE", None, self.downloadClicked),
        ):
            btn = QPushButton(label)
            btn.setObjectName("retroKey")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setProperty("main", "true" if key == "play" else "false")
            btn.setProperty("on", "false")
            btn.setMinimumWidth(74 if key == "play" else 58)
            if tip:
                btn.setToolTip(tr(tip))
            btn.clicked.connect(signal)
            strip.addWidget(btn)
            self.keys[key] = btn
        self.keys["dl"].hide()  # only shown while a stream preview plays
        strip.addSpacing(18)

        search_box = QVBoxLayout()
        search_box.setSpacing(4)
        self.search_caption = QLabel(tr("search_placeholder_short").rstrip(" …").upper())
        self.search_caption.setObjectName("retroCaption")
        self.search = QLineEdit()
        self.search.setObjectName("retroSearch")
        self.search.setPlaceholderText(tr("search_placeholder"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.searchChanged)
        search_box.addWidget(self.search_caption)
        search_box.addWidget(self.search)
        strip.addLayout(search_box, 1)
        strip.addSpacing(18)

        vol = QGridLayout()
        vol.setHorizontalSpacing(12)
        vol.setVerticalSpacing(2)
        self.volume_caption = QLabel(tr("player_volume").upper())
        self.volume_caption.setObjectName("retroCaption")
        vol.addWidget(self.volume_caption, 0, 0, 1, 2)
        self.knob = Knob()
        self.knob.valueChanged.connect(self._on_knob)
        vol.addWidget(self.knob, 1, 0)
        vol_panel = QFrame()
        vol_panel.setObjectName("retroPanel")
        vp = QHBoxLayout(vol_panel)
        vp.setContentsMargins(8, 4, 8, 4)
        self.vol_display = SegmentDisplay("75")
        self.vol_display.setFixedSize(56, 34)
        vp.addWidget(self.vol_display)
        vol.addWidget(vol_panel, 1, 1)
        strip.addLayout(vol)
        root.addLayout(strip)

    # --- state from the player
    def set_playing(self, playing: bool) -> None:
        self.ind_play.setLit(playing)
        self.ind_pause.setLit(not playing)
        self.spectrum.setPlaying(playing)

    def set_flags(self, shuffle: bool, repeat: bool) -> None:
        self.ind_shuffle.setLit(shuffle)
        self.ind_repeat.setLit(repeat)
        for key, on in (("shuffle", shuffle), ("repeat", repeat)):
            btn = self.keys[key]
            btn.setProperty("on", "true" if on else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def set_track(self, artist: str, title: str, album: str = "", year: str = "", bitrate: int = 0, number: int | None = None) -> None:
        self.marquee.setText(f"{artist} — {title}" if artist else title)
        self.sub.setText(" · ".join(x for x in (album, str(year or "")) if x).upper())
        self.track_no.setText(f"{number:02d}"[-2:] if number else "--")
        for w in (self.ind_format, self.ind_stereo):
            w.setLit(bool(artist))
        self.ind_bitrate.setText(f"{bitrate or 320}k")
        self.ind_bitrate.setLit(bool(artist))

    def set_position(self, pos_ms: int, dur_ms: int) -> None:
        secs, total = int(pos_ms / 1000), int(dur_ms / 1000)
        self.clock.setText(f"{min(secs // 60, 99):02d}:{secs % 60:02d}")
        self.pos_lbl.setText(f"{secs // 60:02d}:{secs % 60:02d}")
        self.len_lbl.setText(f"{total // 60:02d}:{total % 60:02d}")
        self.seek.setValue(pos_ms / dur_ms if dur_ms > 0 else 0)

    def set_volume(self, value: int) -> None:
        self.knob.blockSignals(True)
        self.knob.setValue(value)
        self.knob.blockSignals(False)
        self.vol_display.setText(f"{min(value, 99):2d}")

    def _on_knob(self, value: int) -> None:
        self.vol_display.setText(f"{min(value, 99):2d}")
        self.volumeChanged.emit(value)

    def set_levels(self, bands: list[float], vu: list[float]) -> None:
        self.spectrum.setTargets(bands)
        for bar, value in zip(self.vu, vu + vu[-1:] if len(vu) == 1 else vu):
            bar.setValue(value)

    def retranslate(self, tr) -> None:
        self.search_caption.setText(tr("search_placeholder_short").rstrip(" …").upper())
        self.search.setPlaceholderText(tr("search_placeholder"))
        self.volume_caption.setText(tr("player_volume").upper())
        for key, tip in (("eq", "eq_title"), ("prev", "player_prev"), ("play", "player_play"), ("next", "player_next"),
                         ("shuffle", "player_shuffle"), ("repeat", "player_repeat")):
            self.keys[key].setToolTip(tr(tip))
