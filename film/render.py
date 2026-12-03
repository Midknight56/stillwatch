# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Render the recorded terminal and a single caption line."""

from collections import deque
from functools import lru_cache
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

from timeline import FPS, SIZE, load


@lru_cache
def font(name, size):
    return ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/DejaVu{name}.ttf", size)


class Terminal:
    columns = 92

    def __init__(self):
        self.lines = deque([[]], maxlen=18)
        self.column = 0

    def write(self, chunk):
        for char in chunk:
            if char == "\r":
                self.column = 0
            elif char == "\n":
                self.lines.append([])
                self.column = 0
            elif char == "\b":
                self.column = max(0, self.column - 1)
            elif char == "\t":
                self.column = (self.column // 8 + 1) * 8
            else:
                if self.column >= self.columns:
                    self.lines.append([])
                    self.column = 0
                line = self.lines[-1]
                line.extend(" " for _ in range(self.column + 1 - len(line)))
                line[self.column] = char
                self.column += 1

    def frame(self, caption):
        image = Image.new("RGB", SIZE, "#101c22")
        draw = ImageDraw.Draw(image)
        draw.text((32, 17), "Stillwatch", font=font("Sans-Bold", 24), fill="#a8efcb")
        draw.rectangle((24, 58, 1255, 633), fill="#081216")
        for index, line in enumerate(self.lines):
            draw.text((40, 73 + 30 * index), "".join(line),
                      font=font("SansMono", 21), fill="#f7f4ed")
        if draw.textlength(caption, font=font("Sans", 25)) > 1200:
            raise ValueError("Caption does not fit on one line")
        draw.text((640, 671), caption, anchor="mm", font=font("Sans", 25), fill="#f7f4ed")
        return image.tobytes()


def extract_frame(movie, frame, destination):
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", movie,
         "-ss", f"{frame / FPS:.3f}", "-frames:v", "1", "-threads", "1", destination],
        check=True,
    )


def encode(movie, events, captions):
    terminal = Terminal()
    pending = iter(events)
    event = next(pending, None)
    caption_index = 0
    pixels = None
    with subprocess.Popen(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(FPS), "-i", "-", "-an",
         "-c:v", "libx264", "-threads", "2", "-preset", "fast", "-crf", "16",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", movie],
        stdin=subprocess.PIPE,
    ) as encoder:
        with encoder.stdin as stream:
            for frame in range(captions[-1].end * FPS // 1000):
                millis = frame * 1000 // FPS
                while event is not None and event[0] <= millis / 1000:
                    terminal.write(event[1])
                    pixels = None
                    event = next(pending, None)
                if millis >= captions[caption_index].end:
                    caption_index += 1
                    pixels = None
                if pixels is None:
                    pixels = terminal.frame(captions[caption_index].text)
                stream.write(pixels)
        if encoder.wait():
            raise ValueError("Video encoding did not finish")


def render(capture, caption_path, output):
    events, captions, stills = load(capture, caption_path)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".render-", dir=output) as temporary:
        work = Path(temporary)
        movie = work / "stillwatch.mp4"
        encode(movie, events, captions)
        for name, frame in stills.items():
            extract_frame(movie, frame, work / f"{name}.png")
        for path in work.iterdir():
            path.replace(output / path.name)
    print("PASS Film and stills rendered.")


if __name__ == "__main__":
    try:
        render(*map(Path, sys.argv[1:]))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
