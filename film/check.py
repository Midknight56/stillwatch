# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Check the movie, its live receipts and the decoded evidence stills."""

import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops, ImageStat

from render import extract_frame
from timeline import FPS, PHONE_AT, PHONE_SIZE, SIZE, UNWANTED, load


def decoded(path):
    with Image.open(path) as image:
        return image.convert("RGB")


def words(image):
    with tempfile.TemporaryDirectory(prefix="stillwatch-words-") as temporary:
        path = Path(temporary) / "words.png"
        image.save(path)
        visible = subprocess.check_output(
            ["tesseract", path, "stdout", "--psm", "11"], text=True,
            stderr=subprocess.DEVNULL,
        )
    if UNWANTED.search(visible):
        raise ValueError("Blocked text in the film")
    return re.sub(r"[^A-Z0-9]+", " ", visible.upper())


def require(image, expected, name):
    visible = words(image)
    if any(value not in visible for value in expected):
        raise ValueError(f"The live receipt is unreadable in {name}")


def check_audio(movie, plan):
    channels, _, rate = plan.question.params
    actual = subprocess.check_output(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", movie, "-map", "0:a:0",
         "-f", "s16le", "-acodec", "pcm_s16le", "-ar", str(rate), "-ac", str(channels), "-"],
    )
    start = round(plan.question_at * rate) * channels * 2
    end = start + len(plan.question.samples)
    if end > len(actual):
        raise ValueError("The movie is missing the complete guest question")
    # Audio encoding is lossy. Compare the source to the decoded, aligned signal.
    reference = struct.iter_unpack("<h", plan.question.samples)
    decoded_audio = struct.iter_unpack("<h", actual[start:end])
    energy, discrepancy = 0, 0
    for (source,), (sample,) in zip(reference, decoded_audio):
        energy += source * source
        discrepancy += (source - sample) ** 2
    if not energy or discrepancy > energy * 0.40:
        raise ValueError("The movie audio differs from the captured guest question")
    margin = rate * channels // 4
    outside = actual[:max(0, start - margin)] + actual[end + margin:]
    if any(abs(value) > 192 for (value,) in struct.iter_unpack("<h", outside)):
        raise ValueError("Unexpected sound outside the guest question")


def check(capture, captions, output):
    plan = load(capture, captions)
    movie = output / "stillwatch.mp4"
    probe = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", movie]
    ))
    streams = probe["streams"]
    if [stream["codec_type"] for stream in streams] != ["video", "audio"]:
        raise ValueError("The film must contain one video and one guest audio stream")
    video = streams[0]
    if ((video["width"], video["height"]) != SIZE or video["avg_frame_rate"] != f"{FPS}/1"
            or int(video["nb_frames"]) != plan.captions[-1].end * FPS // 1000):
        raise ValueError("The film size, rate or length differs from the plan")
    check_audio(movie, plan)

    terminal_words = {
        "01-opening": ("UNAME A", "CHECKING", "ALERT FAMILY", "LYING"),
        "02-question": ("QUESTION PLAYBACK STARTED",),
        "03-recovery": ("VISION PROCESS EXITED", "ANSWER COUNTDOWN", "ANSWER DEADLINE MET"),
        "04-phone-ok": ("GUARD CLOSED INCIDENT",),
        "05-inbox": ("LOCAL INBOX", "SAM EXAMPLE COM", "SUBJECT STILLWATCH ALERT"),
    }
    phone_words = {
        "01-opening": ("STILLWATCH", "FAMILY ALERT"),
        "03-recovery": ("FAMILY ALERT",),
        "04-phone-ok": ("YOUR OK WAS RECEIVED",),
        "05-inbox": ("CONTACT ALERT",),
    }
    x, y = PHONE_AT
    width, height = PHONE_SIZE
    with tempfile.TemporaryDirectory(prefix="stillwatch-check-") as temporary:
        frame_file = Path(temporary) / "frame.png"
        for name, frame in plan.stills.items():
            extract_frame(movie, frame, frame_file)
            image = decoded(frame_file)
            saved = decoded(output / f"{name}.png")
            if saved.size != image.size or ImageChops.difference(image, saved).getbbox():
                raise ValueError(f"{name} differs from the film")
            if name == "06-gate":
                require(image, ("STILLWATCH RELEASE CHECKS", "T6 STOCK IMAGE", "T6 SECURE IMAGE",
                                "600 OF 600", "T8 UNDER VISION LOAD"), name)
                continue
            require(image.crop((24, 56, 800, 646)), terminal_words[name], name)
            second = frame / FPS - (0 if name == "01-opening" else plan.replay_shift)
            source = next(path for timestamp, path, *_ in reversed(plan.phone) if timestamp <= second)
            phone = image.crop((x, y, x + width, y + height))
            if max(ImageStat.Stat(ImageChops.difference(phone, decoded(source))).mean) > 6:
                raise ValueError(f"The phone panel in {name} differs from the capture")
            if name in phone_words:
                require(phone, phone_words[name], name)
    print("PASS Opening, guest sound, recovery, phone OK, local inbox, gate and stills checked.")


if __name__ == "__main__":
    try:
        check(*map(Path, sys.argv[1:]))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
