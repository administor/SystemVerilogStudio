# ============================================================================
# SystemVerilogStudio
# Copyright (c) 2026 Simon. All Rights Reserved By Simon.
# Author: Simon
# Version: 0.1.0
# Developed: 2026-12
# Contact: 1470240938@qq.com
# License: Non-commercial use only. Commercial use requires permission.
# Notice: Developed with the assistance of AI. Development is in progress.
# ============================================================================
"""Generate the SystemVerilogStudio application icon (svstudio.ico).

Build-time tool (requires Pillow in the dev venv, not at runtime)::

    .venv/Scripts/python.exe packaging/pyinstaller/make_icon.py

Design: flat VS Code-era mark — a #007acc rounded square with a white digital
clock waveform (the thing the IDE actually shows you). Sizes 16..256 so the
exe, taskbar, Explorer and shortcuts all render crisply.
"""

from __future__ import annotations

import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "svstudio.ico")

ACCENT = (0, 122, 204, 255)        # VS Code blue
ACCENT_DARK = (9, 71, 113, 255)    # hover blue
WHITE = (255, 255, 255, 255)

SIZES = (16, 24, 32, 48, 64, 128, 256)


def _rounded(draw: ImageDraw.ImageDraw, box, radius, fill):
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def _draw_waveform(draw: ImageDraw.ImageDraw, s: int, w: int, color) -> None:
    """A digital clock trace: low-high-low-high with a rising pulse tip."""
    # Waveform occupies the middle band of the canvas.
    y_hi = int(s * 0.30)
    y_lo = int(s * 0.62)
    x0 = int(s * 0.16)
    x1 = int(s * 0.84)
    seg = (x1 - x0) // 4
    pts = [
        (x0, y_hi),
        (x0 + seg, y_hi), (x0 + seg, y_lo),
        (x0 + 2 * seg, y_lo), (x0 + 2 * seg, y_hi),
        (x0 + 3 * seg, y_hi), (x0 + 3 * seg, y_lo),
        (x1, y_lo),
    ]
    draw.line(pts, fill=color, width=w, joint="curve")
    # Rising pulse tip after the last low segment.
    draw.line([(x1, y_lo), (x1, y_hi - s // 24)], fill=color, width=w)


def make_icon() -> str:
    master = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(master)
    _rounded(d, (8, 8, 248, 248), 56, ACCENT)
    _draw_waveform(d, 256, 18, WHITE)
    master.save(OUT, sizes=[(s, s) for s in SIZES])
    return OUT


if __name__ == "__main__":
    path = make_icon()
    print("wrote", path, os.path.getsize(path), "bytes")
