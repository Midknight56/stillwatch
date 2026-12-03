# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Lay out the captured terminal and phone frames, then add the last card."""

from collections import deque
from functools import lru_cache
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

from timeline import FPS, PHONE_AT, SETUP_AT, SETUP_PANEL_SIZE, SIZE, load


POSE_AT = (24, 346)
POSE_SIZE = (777, 300)


@lru_cache
def font(name, size):
    return ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/DejaVu{name}.ttf", size)


class Terminal:
    columns = 70

    def __init__(self):
        self.lines = deque([[]], maxlen=22)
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


class Playback:
    def __init__(self, plan):
        self.plan = plan
        self.terminal = Terminal()
        self.text_index = 0
        self.phone_index = -1
        self.cached = None

    def video_frame(self, second, caption, opening):
        terminal, phone = self.plan.terminal, self.plan.phone
        while self.text_index < len(terminal) and terminal[self.text_index][0] <= second:
            self.terminal.write(terminal[self.text_index][1])
            self.text_index += 1
        while self.phone_index + 1 < len(phone) and phone[self.phone_index + 1][0] <= second:
            self.phone_index += 1
        key = self.text_index, self.phone_index, caption, opening
        if self.cached is None or self.cached[0] != key:
            self.cached = key, live_frame(self.terminal, phone[self.phone_index], caption, opening)
        return self.cached[1]


def base(caption):
    image = Image.new("RGB", SIZE, "#101c22")
    draw = ImageDraw.Draw(image)
    face = font("Sans", 23)
    if draw.textlength(caption, font=face) > 1200:
        raise ValueError("Caption does not fit on one line")
    draw.text((640, 675), caption, anchor="mm", font=face, fill="#f7f4ed")
    return image, draw


def pose_panel(posture, bones):
    panel = Image.new("RGB", POSE_SIZE, "#182c32")
    draw = ImageDraw.Draw(panel)
    draw.text((26, 27), "Camera pose", font=font("Sans-Bold", 26), fill="#a8efcb")
    draw.text((26, 65), posture, font=font("Sans", 22), fill="#f7f4ed")
    draw.text((26, 245), "Scripted input", font=font("Sans", 16), fill="#a8efcb")
    for value in range(0, 11):
        mark = value * 26
        draw.line((490 + mark, 20, 490 + mark, 280), fill="#305052")
        draw.line((490, 20 + mark, 750, 20 + mark), fill="#305052")
    for x1, y1, x2, y2 in bones:
        draw.line((490 + x1 * .26, 20 + y1 * .26, 490 + x2 * .26, 20 + y2 * .26),
                  fill="#a8efcb", width=5)
    return panel


def live_frame(terminal, frame, caption, opening):
    image, draw = base(caption)
    draw.text((26, 16), "Stillwatch", font=font("Sans-Bold", 24), fill="#a8efcb")
    draw.text((824, 20), "Family page", font=font("Sans-Bold", 20), fill="#a8efcb")
    draw.rectangle((24, 56, 800, 645), fill="#081216")
    _, phone, _, _, _, posture, bones = frame
    lines = list(terminal.lines)[-11:] if opening else terminal.lines
    for index, line in enumerate(lines):
        draw.text((37, 69 + 25 * index), "".join(line),
                  font=font("SansMono", 18), fill="#f7f4ed")
    with Image.open(phone) as page:
        image.paste(page.convert("RGB"), PHONE_AT)
    if opening:
        image.paste(pose_panel(posture, bones), POSE_AT)
    return image.tobytes()


def setup_frame(page, caption):
    image, _ = base(caption)
    with Image.open(page) as setup:
        image.paste(setup.convert("RGB").resize(SETUP_PANEL_SIZE, Image.Resampling.LANCZOS), SETUP_AT)
    return image.tobytes()


def gate_frame(rows, caption):
    image, draw = base(caption)
    draw.text((65, 56), "Stillwatch release checks", font=font("Sans-Bold", 44), fill="#a8efcb")
    for x, name in ((85, "Check"), (515, "Result"), (1065, "Saved report")):
        draw.text((x, 152), name, font=font("Sans-Bold", 21), fill="#a8efcb")
    for index, row in enumerate(rows):
        y = 194 + index * 75
        draw.rectangle((65, y, 1215, y + 63), fill="#1c3037")
        for x, value in zip((85, 515, 1065), row):
            draw.text((x, y + 20), value, font=font("Sans", 21), fill="#f7f4ed")
    # The times are Stillwatch on emulated machines, never a timing of the system itself.
    draw.text((85, 580), "Measured on QEMU test machines on a shared test PC.", font=font("Sans", 20), fill="#c9d6d2")
    return image.tobytes()


def extract_frame(movie, frame, destination):
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", movie,
         "-ss", f"{frame / FPS:.3f}", "-frames:v", "1", "-threads", "1", destination],
        check=True,
    )


def encode(movie, track, plan):
    playback = Playback(plan)
    captions = plan.captions
    card = gate_frame(plan.gate, captions[-1].text)
    setup = setup_frame(plan.setup, captions[-2].text)
    plan.question.place(track, plan.question_at, captions[-1].end / 1000, plan.reply, plan.reply_at)
    caption_index = 0
    with subprocess.Popen(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(FPS), "-i", "-", "-i", track,
         "-c:v", "libx264", "-threads", "2", "-preset", "fast", "-crf", "16",
         "-c:a", "aac", "-b:a", "160k", "-pix_fmt", "yuv420p", "-movflags", "+faststart", movie],
        stdin=subprocess.PIPE,
    ) as encoder:
        with encoder.stdin as stream:
            for frame in range(captions[-1].end * FPS // 1000):
                millis = frame * 1000 // FPS
                if millis >= captions[caption_index].end:
                    caption_index += 1
                if caption_index == len(captions) - 1:
                    pixels = card
                elif caption_index == len(captions) - 2:
                    pixels = setup
                else:
                    pixels = playback.video_frame(millis / 1000, captions[caption_index].text,
                                                  opening=caption_index == 0)
                stream.write(pixels)
        if encoder.wait():
            raise ValueError("Video encoding did not finish")


def render(capture, caption_path, output):
    plan = load(capture, caption_path)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".render-", dir=output) as temporary:
        work = Path(temporary)
        movie = work / "stillwatch.mp4"
        track = work / "aligned.wav"
        encode(movie, track, plan)
        track.unlink()
        for name, frame in plan.stills.items():
            extract_frame(movie, frame, work / f"{name}.png")
        for path in work.iterdir():
            path.replace(output / path.name)
    print("PASS Product film and six stills rendered.")


if __name__ == "__main__":
    try:
        render(*map(Path, sys.argv[1:]))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
