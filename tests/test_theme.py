"""Theme recoloring, logo and splash rendering."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from src.ui import theme as themes  # noqa: E402

app = QApplication.instance() or QApplication([])


def test_recolor_maps_classic_palette_onto_theme():
    vfd = themes.THEMES["vfd"]
    assert themes.recolor_hex("#F4F4F4", vfd) == vfd.text      # bright text
    assert themes.recolor_hex("#3DDC63", vfd) == vfd.accent    # green accent
    assert themes.recolor_hex("#111315", vfd) == vfd.bg        # darkest surface
    assert themes.recolor_hex("#a0323c", vfd) == "#A0323C"     # reds stay (delete/error)
    classic = themes.THEMES["classic"]
    assert themes.recolor_hex("#3DDC63", classic) == "#3DDC63"  # classic is untouched


def test_recolor_css_swaps_colors_rgba_and_font():
    amber = themes.THEMES["amber"]
    css = f'color: #F4F4F4; background: rgba(22, 26, 32, 0.96); font-family: {themes.CLASSIC_FONT};'
    out = themes.recolor_css(css, amber)
    assert amber.text in out and "0.96)" in out and amber.font in out and "#F4F4F4" not in out


def test_unknown_theme_falls_back_to_default():
    assert themes.resolve("dark.qss").id == themes.DEFAULT_THEME


def test_logo_and_splash_render_for_every_theme():
    for t in themes.THEMES.values():
        img = themes.render_logo(t, 64)
        assert img.pixelColor(32, 32).alpha() > 0
        assert not themes.splash_pixmap(t, "v1.0.3").isNull()
