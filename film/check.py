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

from render import POSE_AT, POSE_SIZE, camera_frame, extract_frame, pose_panel
from timeline import FPS, OUTPUT_SIZE, PHONE_AT, PHONE_SIZE, SETUP_AT, SETUP_PANEL_SIZE, SIZE, SPOKEN_SCENE, UNWANTED, load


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
    visible = f" {words(image)} "
    if any(f" {value} " not in visible for value in expected):
        raise ValueError(f"The live receipt is unreadable in {name}")


def check_panel(frame, at, size, source, name):
    x, y = at
    width, height = size
    panel = frame.crop((x, y, x + width, y + height))
    if max(ImageStat.Stat(ImageChops.difference(panel, source)).mean) > 6:
        raise ValueError(f"The {name} panel differs from the capture")
    return panel


def check_audio(movie, plan):
    channels, _, rate = plan.question.params
    actual = subprocess.check_output(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", movie, "-map", "0:a:0",
         "-f", "s16le", "-acodec", "pcm_s16le", "-ar", str(rate), "-ac", str(channels), "-"],
    )
    passages = [(plan.question_at, plan.question, "guest question")]
    if plan.reply is not None:
        passages.append((plan.reply_at, plan.reply, "recorded reply"))
    margin = rate * channels // 4
    outside = bytearray()
    previous = 0
    for at, passage, name in passages:
        start = round(at * rate) * channels * 2
        end = start + len(passage.samples)
        if end > len(actual):
            raise ValueError(f"The movie is missing the complete {name}")
        # Audio encoding is lossy. Compare the source to the decoded, aligned signal.
        reference = struct.iter_unpack("<h", passage.samples)
        decoded_audio = struct.iter_unpack("<h", actual[start:end])
        energy, discrepancy = 0, 0
        for (source,), (sample,) in zip(reference, decoded_audio):
            energy += source * source
            discrepancy += (source - sample) ** 2
        if not energy or discrepancy > energy * 0.40:
            raise ValueError(f"The movie audio differs from the captured {name}")
        outside.extend(actual[previous:max(0, start - margin)])
        previous = end + margin
    outside.extend(actual[previous:])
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
    if ((video["width"], video["height"]) != OUTPUT_SIZE or video["avg_frame_rate"] != f"{FPS}/1"
            or int(video["nb_frames"]) != plan.captions[-1].end * FPS // 1000):
        raise ValueError("The film size, rate or length differs from the plan")
    check_audio(movie, plan)

    terminal_words = {
        "01-opening": ("CHECKING", "LYING", "QUESTION PLAYBACK STARTED"),
        "02-recovery": ("VISION PROCESS EXITED", "GUARD KILLED WITH SIGKILL", "REPAIR RESTART",
                        "LAUNCH MONITOR RESTARTED GUARD",
                        f"GUARD RELOADED JOURNAL INCIDENT {plan.recovery_incident}",
                        "ANSWER COUNTDOWN", "ANSWER DEADLINE MET SAVED WAIT",
                        f"LOCAL FAMILY ALERT RECEIPT INCIDENT {plan.recovery_incident}"),
        "03-phone-ok": ("GUARD CLOSED INCIDENT",),
        SPOKEN_SCENE: (f"RECORDED REPLY PLACED INCIDENT {plan.reply_incident}",
                       f"ANSWER FINE INCIDENT {plan.reply_incident}",
                       f"GUARD CLOSED INCIDENT {plan.reply_incident}"),
        "04-inbox": ("LOCAL INBOX", "SAM HOME LOCAL", "SUBJECT STILLWATCH ALERT"),
    }
    phone_words = {
        "01-opening": ("STILLWATCH", "CHECKING"),
        "02-recovery": ("FAMILY ALERT", f"INCIDENT {plan.recovery_incident}"),
        "03-phone-ok": ("YOUR OK WAS RECEIVED",),
        SPOKEN_SCENE: ("NORMAL",),
        "04-inbox": ("CONTACT ALERT",),
    }
    with tempfile.TemporaryDirectory(prefix="stillwatch-check-") as temporary:
        frame_file = Path(temporary) / "frame.png"
        for name, frame in plan.stills.items():
            extract_frame(movie, frame, frame_file)
            image = decoded(frame_file)
            saved = decoded(output / f"{name}.png")
            if saved.size != image.size or ImageChops.difference(image, saved).getbbox():
                raise ValueError(f"{name} differs from the film")
            if image.size != OUTPUT_SIZE:
                raise ValueError(f"{name} is not {OUTPUT_SIZE[0]}x{OUTPUT_SIZE[1]}")
            # Panels are drawn at SIZE, so compare them at that size.
            image = image.resize(SIZE, Image.Resampling.LANCZOS)
            if name == "06-gate":
                require(image, ("STILLWATCH RELEASE CHECKS", "T6 STOCK IMAGE", "T6 SECURE IMAGE",
                                "600 OF 600", "T8 UNDER VISION LOAD", "QEMU TEST MACHINES"), name)
                continue
            if name == "05-setup":
                source = decoded(plan.setup).resize(SETUP_PANEL_SIZE, Image.Resampling.LANCZOS)
                setup = check_panel(image, SETUP_AT, SETUP_PANEL_SIZE, source, "setup")
                require(setup, ("HOME SETUP", "ROOM ZONES", "CONTACTS", "QUIET HOURS", "ANSWER WAIT"), name)
                continue
            opening = name == "01-opening"
            require(image.crop((24, 56, 800, 346 if opening else 646)), terminal_words[name], name)
            source = next(entry for entry in reversed(plan.phone) if entry[0] <= frame / FPS)
            phone = check_panel(image, PHONE_AT, PHONE_SIZE, decoded(source[1]), "phone")
            require(phone, phone_words[name], name)
            if opening:
                posture = source[-2]
                expected = pose_panel(posture, camera_frame(capture.parent, frame / FPS))
                pose = check_panel(image, POSE_AT, POSE_SIZE, expected, "pose")
                require(pose, ("CAMERA", "LYING"), name)
    answer = "spoken OK" if plan.reply is not None else "phone OK"
    print(f"PASS Opening, guest sound, recovery, {answer}, local inbox, gate and stills checked.")


if __name__ == "__main__":
    try:
        check(*map(Path, sys.argv[1:]))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
