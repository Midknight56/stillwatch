# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Check the movie format, live receipts and decoded evidence stills."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops

from render import extract_frame
from timeline import FPS, SIZE, load


def decoded(path):
    with Image.open(path) as image:
        return image.convert("RGB")


def check(capture, captions, output):
    _, planned, stills = load(capture, captions)
    movie = output / "stillwatch.mp4"
    probe = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", movie]
    ))
    streams = probe["streams"]
    if len(streams) != 1 or streams[0]["codec_type"] != "video":
        raise ValueError("The film must contain one silent video stream")
    video = streams[0]
    if ((video["width"], video["height"]) != SIZE or video["avg_frame_rate"] != f"{FPS}/1"
            or int(video["nb_frames"]) != planned[-1].end * FPS // 1000):
        raise ValueError("The film size, rate or length differs from the plan")

    words = {"01-opening": ("UNAME -A", "CHECKING"), "02-alert": ("ALERT_FAMILY",),
             "03-receipt": ("SW-",)}
    with tempfile.TemporaryDirectory(prefix="stillwatch-check-") as temporary:
        frame_file = Path(temporary) / "frame.png"
        for name, frame in stills.items():
            extract_frame(movie, frame, frame_file)
            image = decoded(frame_file)
            saved = decoded(output / f"{name}.png")
            if saved.size != image.size or ImageChops.difference(image, saved).getbbox():
                raise ValueError(f"{name} differs from the film")
            visible = subprocess.check_output(
                ["tesseract", frame_file, "stdout", "--psm", "11"], text=True,
            ).upper()
            if not all(word in visible for word in words[name]):
                raise ValueError(f"The live receipt is unreadable in {name}")
    print("PASS Film length, opening, alert and stills checked.")


if __name__ == "__main__":
    try:
        check(*map(Path, sys.argv[1:]))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
