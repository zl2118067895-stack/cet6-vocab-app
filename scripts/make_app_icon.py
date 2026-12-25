"""Generate a clean multi-resolution minimalist Windows .ico file using PySide6."""

from __future__ import annotations

import os
import struct
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#2563EB"/>
      <stop offset="100%" stop-color="#1E40AF"/>
    </linearGradient>
  </defs>
  <rect x="16" y="16" width="224" height="224" rx="54" fill="url(#bg)"/>
  <rect x="52" y="64" width="66" height="128" rx="16" fill="#FFFFFF" fill-opacity="0.96"/>
  <rect x="138" y="64" width="66" height="128" rx="16" fill="#FFFFFF" fill-opacity="0.72"/>
  <rect x="68" y="96" width="34" height="10" rx="5" fill="#2563EB"/>
  <rect x="68" y="120" width="26" height="10" rx="5" fill="#EA580C"/>
  <rect x="154" y="96" width="34" height="10" rx="5" fill="#2563EB"/>
  <rect x="154" y="120" width="26" height="10" rx="5" fill="#2563EB"/>
</svg>
"""


def build_ico(out_path: Path, sizes: tuple[int, ...] = (16, 32, 48, 64, 128, 256)) -> None:
    app = QGuiApplication.instance() or QGuiApplication([])
    _ = app
    renderer = QSvgRenderer(QByteArray(ICON_SVG.encode("utf-8")))

    png_blobs: list[tuple[int, bytes]] = []
    for sz in sizes:
        img = QImage(sz, sz, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter)
        painter.end()

        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "PNG")
        png_blobs.append((sz, bytes(buf.data())))

    # Standard Windows ICO container with embedded PNG frames
    header = struct.pack("<HHH", 0, 1, len(png_blobs))
    offset = 6 + 16 * len(png_blobs)
    directory = bytearray()
    payload = bytearray()
    for sz, blob in png_blobs:
        dim = 0 if sz >= 256 else sz
        directory.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset))
        payload.extend(blob)
        offset += len(blob)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(header + bytes(directory) + bytes(payload))


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    target = root / "assets" / "app_icon.ico"
    build_ico(target)
    print(f"[OK] Generated {target} ({target.stat().st_size / 1024:.1f} KB)")
