"""Generate the M-Player SVG logo and multi-resolution Windows ICO from the default theme."""

import sys
from pathlib import Path
import struct
from PySide6.QtCore import QByteArray, QBuffer
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from src.ui.theme import DEFAULT_THEME, THEMES, logo_svg  # noqa: E402

# The exe/desktop icon uses the default theme; the running app switches its window icon with the theme.
SVG_CONTENT = logo_svg(THEMES[DEFAULT_THEME])


def create_multi_ico(images: list[tuple[int, int, bytes]], out_path: Path):
    """Write standard multi-resolution Windows ICO with embedded PNGs."""
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + len(images) * 16
    entries = []
    blobs = []
    for w, h, png_bytes in images:
        b_w = 0 if w == 256 else w
        b_h = 0 if h == 256 else h
        size = len(png_bytes)
        entry = struct.pack("<BBBBHHII", b_w, b_h, 0, 0, 1, 32, size, offset)
        entries.append(entry)
        blobs.append(png_bytes)
        offset += size

    with open(out_path, "wb") as f:
        f.write(header)
        for e in entries:
            f.write(e)
        for b in blobs:
            f.write(b)


def main():
    _app = QGuiApplication.instance() or QGuiApplication([])  # QSvgRenderer needs a GUI app
    base = Path(__file__).resolve().parent.parent
    assets = base / "assets"
    assets.mkdir(parents=True, exist_ok=True)

    logo_svg = assets / "logo.svg"
    logo_svg.write_text(SVG_CONTENT, encoding="utf-8")
    print(f"Wrote {logo_svg}")

    renderer = QSvgRenderer(QByteArray(SVG_CONTENT.encode("utf-8")))
    sizes = [16, 24, 32, 48, 64, 128, 256]
    png_images = []

    for s in sizes:
        img = QImage(s, s, QImage.Format_ARGB32)
        img.fill(0)
        p = QPainter(img)
        renderer.render(p)
        p.end()

        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QBuffer.WriteOnly)
        img.save(buf, "PNG")
        png_images.append((s, s, bytes(ba)))

    ico_path = assets / "icon.ico"
    create_multi_ico(png_images, ico_path)
    print(f"Wrote {ico_path} with sizes: {sizes}")

    # Write 256x256 PNG for Linux desktops and AppImage
    png_256 = next(b for s, _, b in png_images if s == 256)
    png_path = assets / "icon.png"
    png_path.write_bytes(png_256)
    print(f"Wrote {png_path} (256x256 PNG)")


if __name__ == "__main__":
    main()

