# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Lay out the captured terminal and phone frames, then add the last card."""

from collections import deque
from functools import lru_cache
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

from timeline import FPS, OUTPUT_SIZE, PHONE_AT, SETUP_AT, SETUP_PANEL_SIZE, SIZE, load, milliseconds


POSE_AT = (24, 346)
POSE_SIZE = (777, 300)
CAMERA_SIDE = 300
# One place for the film's look: a warm family home. The guest terminal stays black.
THEME = {
    "page": "#faf6f0", "panel": "#ffffff", "text": "#2b2622", "muted": "#6a5d52",
    "edge": "#e6dccf", "accent": "#b8502a", "sage": "#4c7a5a", "warm": "#d9653b",
    "terminal": "#0b0b0b", "terminal_text": "#f6f2eb",
}


def camera_frame(take, second):
    """The camera view for this film time: a real stock video frame with vision's result on it."""
    frames = sorted((take / "camera").glob("[0-9][0-9][0-9][0-9].png"))
    if not frames:
        raise ValueError("Make the camera frames first: film/stock/build.py camera")
    return frames[min(len(frames) - 1, max(0, round(second * FPS)))]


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
    def __init__(self, plan, take):
        self.plan = plan
        self.take = take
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
        camera = camera_frame(self.take, second) if opening else None
        key = self.text_index, self.phone_index, caption, opening, camera
        if self.cached is None or self.cached[0] != key:
            self.cached = key, live_frame(self.terminal, phone[self.phone_index], caption, camera)
        return self.cached[1]


def base(caption):
    image = Image.new("RGB", SIZE, THEME["page"])
    draw = ImageDraw.Draw(image)
    face = font("Serif", 23)
    if draw.textlength(caption, font=face) > 1200:
        raise ValueError("Caption does not fit on one line")
    draw.line((24, 656, SIZE[0] - 24, 656), fill=THEME["edge"], width=2)
    draw.text((640, 686), caption, anchor="mm", font=face, fill=THEME["text"])
    return image, draw


def pose_panel(posture, camera):
    panel = Image.new("RGB", POSE_SIZE, THEME["panel"])
    draw = ImageDraw.Draw(panel)
    with Image.open(camera) as view:
        panel.paste(view.convert("RGB").resize((CAMERA_SIDE, CAMERA_SIDE)), (0, 0))
    draw.rectangle((0, 0, POSE_SIZE[0] - 1, POSE_SIZE[1] - 1), outline=THEME["edge"], width=2)
    left = CAMERA_SIDE + 32
    draw.rectangle((left, 30, left + 6, 64), fill=THEME["warm"])
    draw.text((left + 18, 28), "Camera", font=font("Sans-Bold", 30), fill=THEME["text"])
    draw.text((left, 74), "Pose report sent to the guard", font=font("Sans", 18), fill=THEME["muted"])
    draw.text((left, 104), posture, font=font("Serif-Bold", 46), fill=THEME["text"])
    draw.text((left, 206), "Real video. The body points and result", font=font("Sans", 17), fill=THEME["muted"])
    draw.text((left, 230), "on it come from Stillwatch vision.", font=font("Sans", 17), fill=THEME["muted"])
    return panel


def live_frame(terminal, frame, caption, camera):
    image, draw = base(caption)
    opening = camera is not None
    draw.text((26, 14), "Stillwatch", font=font("Serif-Bold", 26), fill=THEME["accent"])
    draw.text((824, 20), "Family page", font=font("Serif-Bold", 20), fill=THEME["sage"])
    draw.rounded_rectangle((24, 56, 800, 645), 10, fill=THEME["terminal"])
    _, phone, _, _, _, posture, _ = frame
    lines = list(terminal.lines)[-11:] if opening else terminal.lines
    for index, line in enumerate(lines):
        draw.text((37, 69 + 25 * index), "".join(line),
                  font=font("SansMono", 18), fill=THEME["terminal_text"])
    with Image.open(phone) as page:
        image.paste(page.convert("RGB"), PHONE_AT)
    draw.rectangle((PHONE_AT[0] - 1, PHONE_AT[1] - 1, PHONE_AT[0] + 430, PHONE_AT[1] + 590), outline=THEME["edge"])
    if opening:
        image.paste(pose_panel(posture, camera), POSE_AT)
    return image.tobytes()


def setup_frame(page, caption):
    image, _ = base(caption)
    with Image.open(page) as setup:
        image.paste(setup.convert("RGB").resize(SETUP_PANEL_SIZE, Image.Resampling.LANCZOS), SETUP_AT)
    return image.tobytes()


def gate_frame(rows, caption):
    image, draw = base(caption)
    draw.text((65, 56), "Stillwatch release checks", font=font("Serif-Bold", 44), fill=THEME["accent"])
    for x, name in ((85, "Check"), (515, "Result"), (1065, "Saved report")):
        draw.text((x, 152), name, font=font("Sans-Bold", 21), fill=THEME["sage"])
    for index, row in enumerate(rows):
        y = 194 + index * 75
        draw.rounded_rectangle((65, y, 1215, y + 63), 14, fill=THEME["panel"], outline=THEME["edge"], width=2)
        for x, value in zip((85, 515, 1065), row):
            draw.text((x, y + 20), value, font=font("Sans", 21), fill=THEME["text"])
    # The times are Stillwatch on emulated machines, never a timing of the system itself.
    draw.text((85, 580), "Measured on QEMU test machines on a shared test PC.", font=font("Sans", 20), fill=THEME["muted"])
    return image.tobytes()


def extract_frame(movie, frame, destination):
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", movie,
         "-ss", f"{frame / FPS:.3f}", "-frames:v", "1", "-threads", "1", destination],
        check=True,
    )


def read_narration(path, captions):
    """Spoken lines for the text bar (take/narration.srt), one per numbered block.

    Each line shows from its start until the next line starts. The lines must cover the film,
    and none may cross a scene edge, so the bar always speaks about the scene on screen.
    """
    lines = []
    for block in path.read_text(encoding="utf-8").replace("\r\n", "\n").strip().split("\n\n"):
        rows = block.split("\n")
        match = re.fullmatch(r"(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+)", rows[1] if len(rows) == 3 else "")
        if not match:
            raise ValueError("Use one line per numbered narration block")
        start, end = milliseconds(match.groups()[:4]), milliseconds(match.groups()[4:])
        if start != (lines[-1][1] if lines else 0) or end <= start:
            raise ValueError("Narration lines must cover the film in order")
        lines.append((start, end, rows[2]))
    edges = {caption.end for caption in captions}
    if lines[-1][1] != captions[-1].end or not edges <= {end for _, end, _ in lines}:
        raise ValueError("Narration lines must end on every scene edge")
    return lines


def encode(movie, track, plan, take):
    playback = Playback(plan, take)
    captions = plan.captions
    narration_path = take / "narration.srt"
    narration = read_narration(narration_path, captions) if narration_path.is_file() else None
    card = gate_frame(plan.gate, captions[-1].text)
    setup = setup_frame(plan.setup, captions[-2].text)
    cards = {}
    line_index = 0
    plan.question.place(track, plan.question_at, captions[-1].end / 1000, plan.reply, plan.reply_at)
    caption_index = 0
    with subprocess.Popen(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(FPS), "-i", "-", "-i", track,
         "-vf", f"scale={OUTPUT_SIZE[0]}:{OUTPUT_SIZE[1]}:flags=lanczos",
         "-c:v", "libx264", "-threads", "2", "-preset", "fast", "-crf", "16",
         "-c:a", "aac", "-b:a", "160k", "-pix_fmt", "yuv420p", "-movflags", "+faststart", movie],
        stdin=subprocess.PIPE,
    ) as encoder:
        with encoder.stdin as stream:
            for frame in range(captions[-1].end * FPS // 1000):
                millis = frame * 1000 // FPS
                if millis >= captions[caption_index].end:
                    caption_index += 1
                text = captions[caption_index].text
                if narration:
                    while millis >= narration[line_index][1]:
                        line_index += 1
                    text = narration[line_index][2]
                if caption_index == len(captions) - 1:
                    pixels = cards.get(text) or cards.setdefault(text, gate_frame(plan.gate, text)) if narration else card
                elif caption_index == len(captions) - 2:
                    pixels = cards.get(text) or cards.setdefault(text, setup_frame(plan.setup, text)) if narration else setup
                else:
                    pixels = playback.video_frame(millis / 1000, text, opening=caption_index == 0)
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
        encode(movie, track, plan, capture.parent)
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
