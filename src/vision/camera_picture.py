# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Make the family page's camera picture: the frame vision read, with the body points it found."""
from io import BytesIO
import os

from PIL import Image, ImageDraw

LONG_SIDE = 480
QUALITY = 80
BONES = ((11, 12), (11, 13), (13, 15), (12, 14), (14, 16), (11, 23), (12, 24), (23, 24),
         (23, 25), (25, 27), (24, 26), (26, 28), (27, 31), (28, 32), (0, 11), (0, 12))
LINE, EDGE, DOT = "#4c7a5a", "#ffffff", "#d9653b"


def picture(image, points):
    """Return JPEG bytes: the frame scaled to LONG_SIDE with points (0 to 1) drawn on it."""
    image = image.convert("RGB")
    scale = LONG_SIDE / max(image.size)
    if scale < 1:
        image = image.resize((round(image.width * scale), round(image.height * scale)),
                             Image.Resampling.BILINEAR)
    width, height = image.size
    where = [None if point is None else (point[0] * width, point[1] * height) for point in points]
    draw = ImageDraw.Draw(image)
    for a, b in BONES:
        if where[a] and where[b]:
            draw.line((*where[a], *where[b]), fill=EDGE, width=5)
            draw.line((*where[a], *where[b]), fill=LINE, width=3)
    for point in where:
        if point:
            draw.ellipse((point[0] - 3, point[1] - 3, point[0] + 3, point[1] + 3), fill=DOT)
    out = BytesIO()
    image.save(out, "JPEG", quality=QUALITY)
    return out.getvalue()


def store(data, path):
    """Replace the picture at path in one step, so the page never reads half a file."""
    temporary = f"{path}.part"
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    try:
        if os.write(fd, data) != len(data):
            raise OSError("incomplete camera picture")
    finally:
        os.close(fd)
    os.replace(temporary, path)
