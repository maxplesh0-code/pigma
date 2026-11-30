"""Generate the application icon. Flat shapes only, no gradients or glow."""
from __future__ import annotations

import math
import os

from PIL import Image, ImageDraw

SIZES = [16, 24, 32, 48, 64, 128, 256]
BACKGROUND = (32, 38, 46, 255)
FRAME = (226, 230, 234, 255)
ACCENT = (62, 134, 204, 255)


def draw(size: int) -> Image.Image:
    scale = 8
    canvas = size * scale
    image = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw_tool = ImageDraw.Draw(image)
    radius = int(canvas * 0.16)
    draw_tool.rounded_rectangle([0, 0, canvas - 1, canvas - 1], radius=radius,
                               fill=BACKGROUND)

    # A plain aperture hexagon: recognisable at 16 px, no decoration.
    centre_x = canvas / 2
    centre_y = canvas * 0.44
    outer = canvas * 0.28
    points = []
    for index in range(6):
        angle = 3.14159265 / 3 * index - 3.14159265 / 6
        points.append((centre_x + outer * math.cos(angle),
                       centre_y + outer * math.sin(angle)))
    draw_tool.polygon(points, outline=FRAME, width=max(2, int(canvas * 0.045)))

    # A single blade line, and an accent bar standing for the converted file.
    draw_tool.line([points[0], points[3]], fill=FRAME, width=max(2, int(canvas * 0.035)))
    bar_height = canvas * 0.08
    draw_tool.rectangle([canvas * 0.24, canvas * 0.79,
                         canvas * 0.76, canvas * 0.79 + bar_height], fill=ACCENT)
    return image.resize((size, size), Image.LANCZOS)


def build(path: str) -> str:
    frames = [draw(size) for size in SIZES]
    frames[-1].save(path, format="ICO",
                    sizes=[(size, size) for size in SIZES])
    png_path = os.path.splitext(path)[0] + ".png"
    frames[-1].save(png_path, format="PNG")
    return path


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    print(build(os.path.join(here, "app.ico")))
