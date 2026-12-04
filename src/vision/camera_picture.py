# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Make the family page's camera picture: the frame vision read, with the body points it found."""
from io import BytesIO
import os


SIDE = 360
MARGIN = 1.4
QUALITY = 80
BONES = ((11, 12), (11, 13), (13, 15), (12, 14), (14, 16), (11, 23), (12, 24), (23, 24),
         (23, 25), (25, 27), (24, 26), (26, 28), (27, 31), (28, 32), (0, 11), (0, 12))
LINE, EDGE, DOT = "#4c7a5a", "#ffffff", "#d9653b"


def body_square(points, width, height):
    """A square of the frame around the body points, so a small phone shows the person."""
    shown = [(x * width, y * height) for x, y in (point for point in points if point)]
    short = min(width, height)
    if not shown:
        return ((width - short) // 2, (height - short) // 2, short)
    xs, ys = [x for x, _ in shown], [y for _, y in shown]
    side = round(min(short, max(short / 4, MARGIN * max(max(xs) - min(xs), max(ys) - min(ys)))))
    left = round(min(max(0, (min(xs) + max(xs)) / 2 - side / 2), width - side))
    top = round(min(max(0, (min(ys) + max(ys)) / 2 - side / 2), height - side))
    return left, top, side


def picture(image, points):
    """Return JPEG bytes: a square around the body, SIDE pixels wide, with points (0 to 1) drawn."""
    # PIL loads here, so store() and the pose fixture work without it.
    from PIL import Image, ImageDraw

    if isinstance(image, (bytes, bytearray, memoryview)):
        image = Image.open(BytesIO(image))
    image = image.convert("RGB")
    width, height = image.size
    left, top, side = body_square(points, width, height)
    image = image.crop((left, top, left + side, top + side)).resize((SIDE, SIDE), Image.Resampling.BILINEAR)
    scale = SIDE / side
    where = [None if point is None else ((point[0] * width - left) * scale, (point[1] * height - top) * scale)
             for point in points]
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


def store(data, path, owner=None):
    """Replace the picture at path in one step, so the page never reads half a file.

    On the device the file goes to owner (the web user) with mode 0600, so only web reads it.
    """
    temporary = f"{path}.part"
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        if owner and os.geteuid() == 0:
            os.fchown(fd, *owner)
        if os.write(fd, data) != len(data):
            raise OSError("incomplete camera picture")
    finally:
        os.close(fd)
    os.replace(temporary, path)
