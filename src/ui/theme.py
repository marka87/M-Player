"""Retro themes: recolors the existing dark UI (QSS, inline styles, icons) into one of several palettes.

The original dark stylesheet stays the single source of layout. Every hex/rgba color in it is classified
(surface gray, text gray, green accent, other) and mapped onto the active palette, so new UI code keeps
working with any theme as long as it uses the classic dark colors.
"""

from __future__ import annotations

import colorsys
import re
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QByteArray, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QIconEngine, QImage, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QWidget


@dataclass(frozen=True)
class Theme:
    id: str
    bg: str          # darkest surface (window background)
    surface: str     # most elevated surface (cards, hovered rows)
    text: str
    dim: str
    faint: str
    accent: str
    glow: bool       # lit segments glow (VFD/LED) or cast a shadow (reflective LCD)
    font: str        # QSS font-family list
    rim: str         # icon / splash frame color


THEMES: dict[str, Theme] = {
    "classic": Theme("classic", "#111315", "#333A46", "#F4F4F4", "#A0A6AD", "#4B5563", "#3DDC63", True,
                     '"Segoe UI Variable", "Segoe UI", system-ui, sans-serif', "#262D37"),
    "vfd": Theme("vfd", "#040908", "#14302B", "#6FF7DC", "#3FB6A0", "#24564D", "#4FE8C8", True,
                 '"Consolas", "Cascadia Mono", "DejaVu Sans Mono", monospace', "#B9BDC2"),
    "amber": Theme("amber", "#0B0602", "#3A240C", "#FFB23A", "#C77712", "#6B4312", "#FF9F1C", True,
                   '"Lucida Console", "Consolas", "DejaVu Sans Mono", monospace', "#3A3632"),
    "pocket": Theme("pocket", "#B7C296", "#8E9A70", "#1F2617", "#3F4A2E", "#66734F", "#C93A22", False,
                    '"Consolas", "Cascadia Mono", "DejaVu Sans Mono", monospace', "#D3CDBF"),
}
DEFAULT_THEME = "vfd"
CLASSIC_FONT = THEMES["classic"].font

_current = THEMES[DEFAULT_THEME]


def current() -> Theme:
    return _current


def resolve(theme_id: str | None) -> Theme:
    """Unknown ids (e.g. the old 'dark.qss' setting) fall back to the default theme."""
    return THEMES.get(theme_id or "", THEMES[DEFAULT_THEME])


# ---------------------------------------------------------------- color mapping

def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _mix(a: str, b: str, t: float) -> tuple[int, int, int]:
    t = min(1.0, max(0.0, t))
    ra, rb = _hex_to_rgb(a), _hex_to_rgb(b)
    return tuple(round(x + (y - x) * t) for x, y in zip(ra, rb))


def _map_rgb(rgb: tuple[int, int, int], theme: Theme) -> tuple[int, int, int]:
    if theme.id == "classic":
        return rgb
    r, g, b = rgb
    hue, sat, val = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255

    if sat > 0.3 and 0.22 < hue < 0.47:  # the classic green accent family
        if val < 0.35:  # dark green tints used for selected/active backgrounds and icons on green
            return _mix(theme.bg, theme.accent, 0.22)
        if val < 0.65:  # pressed accent
            return _mix(theme.accent, theme.bg, 0.25)
        return _hex_to_rgb(theme.accent)
    if sat > 0.1 and (hue < 0.06 or hue > 0.9):  # reds: errors and delete buttons stay recognizable
        return rgb
    if lum >= 0.8:
        return _hex_to_rgb(theme.text)
    if lum >= 0.5:
        return _hex_to_rgb(theme.dim)
    if lum >= 0.28:
        return _hex_to_rgb(theme.faint)
    return _mix(theme.bg, theme.surface, (lum - 0.075) / 0.15)


def recolor_hex(color: str, theme: Theme | None = None) -> str:
    r, g, b = _map_rgb(_hex_to_rgb(color), theme or _current)
    return f"#{r:02X}{g:02X}{b:02X}"


def qcolor(color: str) -> QColor:
    """QColor for a classic-palette color, mapped onto the active theme (for paint code)."""
    return QColor(recolor_hex(color))


_HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
_RGBA_RE = re.compile(r"rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([\d.]+)\s*\)")


def recolor_css(css: str, theme: Theme | None = None) -> str:
    theme = theme or _current
    if theme.id == "classic" or not css:
        return css
    css = _HEX_RE.sub(lambda m: recolor_hex(m.group(0), theme), css)
    css = _RGBA_RE.sub(lambda m: "rgba({}, {}, {}, {})".format(*_map_rgb(tuple(int(m.group(i)) for i in (1, 2, 3)), theme), m.group(4)), css)
    return css.replace(CLASSIC_FONT, theme.font)


# ---------------------------------------------------------------- applying a theme

_ORIG_SET_STYLESHEET = QWidget.setStyleSheet
_ORIG_PROP = "_classicStyleSheet"


def _themed_set_stylesheet(widget: QWidget, css: str) -> None:
    widget.setProperty(_ORIG_PROP, css)
    _ORIG_SET_STYLESHEET(widget, recolor_css(css))


def install() -> None:
    """Route every inline setStyleSheet() through the theme, keeping the classic original for live switching."""
    QWidget.setStyleSheet = _themed_set_stylesheet


_qss_template = ""


def apply(app: QApplication, theme_id: str, qss_template: str | None = None) -> Theme:
    """Activate a theme. The classic QSS template is remembered so later switches can omit it."""
    global _current, _qss_template
    if qss_template is not None:
        _qss_template = qss_template
    _current = resolve(theme_id)
    # Widgets without a QSS color rule fall back to the palette, so it must follow the theme too.
    # Set it before the stylesheet: restyling repolishes every widget and picks the palette up then.
    pal = app.palette()
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(role, QColor(_current.text))
    pal.setColor(QPalette.PlaceholderText, QColor(_current.dim))
    app.setPalette(pal)
    app.setStyleSheet(recolor_css(_qss_template) + _extra_qss(_current))
    for w in app.allWidgets():
        orig = w.property(_ORIG_PROP)
        if orig:
            _ORIG_SET_STYLESHEET(w, recolor_css(orig))
    _icon_cache.clear()
    app.setWindowIcon(app_icon(_current))
    for w in app.topLevelWidgets():
        w.update()
    return _current


# Small per-theme touches the generic recoloring cannot express (square vs. rounded hardware).
# Appended after recoloring, so colors here are already final theme colors.
_FRAME = {"vfd": ("#000000", 6), "amber": ("#3A3632", 3), "pocket": ("#4A4C40", 10)}


def _extra_qss(theme: Theme) -> str:
    if theme.id not in _FRAME:
        return ""
    border, radius = _FRAME[theme.id]
    # The classic QSS sets the font only on the main window; retro themes want it on every widget.
    return (f"* {{ font-family: {theme.font}; }}\n"
            f"QFrame#retroDisplay {{ background-color: {theme.bg}; border: 3px solid {border}; "
            f"border-radius: {radius}px; }}")


# ---------------------------------------------------------------- icons

_icon_cache: dict[tuple, QPixmap] = {}


class ThemedSvgIconEngine(QIconEngine):
    """Renders an SVG icon with its colors mapped onto the current theme at paint time,
    so existing buttons follow a live theme switch without being rebuilt."""

    def __init__(self, svg_path: Path):
        super().__init__()
        self.svg_path = Path(svg_path)
        self._source = self.svg_path.read_text(encoding="utf-8") if self.svg_path.is_file() else ""

    def pixmap(self, size: QSize, mode, state) -> QPixmap:
        key = (str(self.svg_path), _current.id, size.width(), size.height(), int(mode.value) if hasattr(mode, "value") else int(mode))
        pix = _icon_cache.get(key)
        if pix is None:
            img = QImage(size, QImage.Format_ARGB32_Premultiplied)
            img.fill(0)
            if self._source:
                renderer = QSvgRenderer(QByteArray(recolor_css(self._source).encode("utf-8")))
                p = QPainter(img)
                if mode == QIcon.Disabled:
                    p.setOpacity(0.4)
                renderer.render(p)
                p.end()
            pix = QPixmap.fromImage(img)
            _icon_cache[key] = pix
        return pix

    def paint(self, painter: QPainter, rect: QRect, mode, state) -> None:
        painter.drawPixmap(rect, self.pixmap(rect.size(), mode, state))

    def actualSize(self, size: QSize, mode, state) -> QSize:
        return size

    def clone(self) -> "ThemedSvgIconEngine":
        return ThemedSvgIconEngine(self.svg_path)


def themed_icon(svg_path: Path) -> QIcon:
    return QIcon(ThemedSvgIconEngine(svg_path))


# ---------------------------------------------------------------- app icon (shared with scripts/generate_logo.py)

def logo_svg(theme: Theme) -> str:
    """Equalizer-'M' logo. Classic keeps the original green pill bars; retro themes draw them as LED cells."""
    if theme.id == "classic":
        bars = "".join(
            f'<rect x="{x}" y="{y}" width="12" height="{h}" rx="6" fill="#1DB954"/>'
            for x, y, h in ((25, 28, 72), (47, 46, 40), (69, 46, 40), (91, 28, 72))
        )
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128">'
                '<rect x="6" y="6" width="116" height="116" rx="28" fill="#13171C" stroke="#262D37" stroke-width="2"/>'
                f'{bars}</svg>')

    on, off = theme.text, "#{:02X}{:02X}{:02X}".format(*_mix(theme.bg, theme.text, 0.12))
    radius = {"vfd": 14, "amber": 8, "pocket": 26}.get(theme.id, 16)
    cells = []
    for x, lit_from, lit_to in ((22, 0, 9), (46, 2, 7), (70, 2, 7), (94, 0, 9)):
        for row in range(9):
            y = 28 + row * 8
            lit = lit_from <= row < lit_to
            cells.append(f'<rect x="{x}" y="{y}" width="14" height="6" rx="1" fill="{on if lit else off}"/>')
    glow = ('<filter id="g" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="2.2" result="b"/>'
            '<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>') if theme.glow else ""
    group = 'filter="url(#g)"' if theme.glow else ""
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128">'
            f'<defs>{glow}</defs>'
            f'<rect x="4" y="4" width="120" height="120" rx="{radius}" fill="{theme.rim}"/>'
            f'<rect x="12" y="16" width="104" height="96" rx="{max(4, radius - 8)}" fill="{theme.bg}"/>'
            f'<g {group}>{"".join(cells)}</g></svg>')


def render_logo(theme: Theme, size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    QSvgRenderer(QByteArray(logo_svg(theme).encode("utf-8"))).render(p)
    p.end()
    return img


def app_icon(theme: Theme) -> QIcon:
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(QPixmap.fromImage(render_logo(theme, s)))
    return icon


# ---------------------------------------------------------------- splash screen

def splash_pixmap(theme: Theme, version: str) -> QPixmap:
    from src.ui.retro_widgets import paint_segments

    pix = QPixmap(460, 300)
    pix.fill(QColor(theme.rim if theme.id != "classic" else "#12161A"))
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    glass = QRect(14, 14, 432, 272)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(theme.bg))
    p.drawRoundedRect(glass, 10, 10)

    p.drawImage(QPoint(36, 44), render_logo(theme, 96))
    font = p.font()
    font.setFamily(theme.font.split(",")[0].strip().strip('"'))
    font.setPixelSize(30)
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor(theme.text))
    p.drawText(QRect(150, 52, 280, 40), Qt.AlignLeft | Qt.AlignVCenter, "M-PLAYER")
    font.setPixelSize(11)
    font.setBold(False)
    font.setLetterSpacing(font.SpacingType.AbsoluteSpacing, 3)
    p.setFont(font)
    p.setPen(QColor(theme.dim))
    p.drawText(QRect(152, 92, 280, 20), Qt.AlignLeft | Qt.AlignVCenter, "DIGITAL AUDIO SYSTEM")

    # Version in segment digits, e.g. "1.0.3" -> "1-0-3"
    digits = "".join(c if c.isdigit() else "-" for c in version.lstrip("vV"))
    paint_segments(p, QRect(150, 128, 260, 64), digits, theme)

    # "Loading" LED row
    on = QColor(theme.text)
    off = QColor(*_mix(theme.bg, theme.text, 0.12))
    for i in range(24):
        p.setBrush(on if i < 16 else off)
        p.drawRect(QRect(36 + i * 16, 230, 12, 8))
    p.setPen(QColor(theme.dim))
    p.drawText(QRect(36, 246, 384, 20), Qt.AlignLeft | Qt.AlignVCenter, "LOADING LIBRARY …")
    p.end()
    return pix
