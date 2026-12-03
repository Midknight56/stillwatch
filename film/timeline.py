# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Read the capture and verify the order of the live receipts."""

from dataclasses import dataclass
import json
import math
import re


FPS = 20
SIZE = (1280, 720)
UNWANTED = re.compile(
    r"\b(?:helper|helper|helper|ffmpeg|tesseract|playwright|qvm|l[1-9]-sol-\w+)\b",
    re.IGNORECASE,
)
STAMP = r"(\d\d):(\d\d):(\d\d),(\d{3})"


@dataclass(frozen=True)
class Caption:
    start: int
    end: int
    text: str


def milliseconds(fields):
    hours, minutes, seconds, fraction = map(int, fields)
    if minutes >= 60 or seconds >= 60:
        raise ValueError("Invalid caption time")
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + fraction


def read_captions(path):
    captions = []
    for index, block in enumerate(path.read_text(encoding="utf-8").strip().split("\n\n"), 1):
        lines = block.splitlines()
        if len(lines) != 3 or lines[0] != str(index):
            raise ValueError("Use one line per numbered caption")
        match = re.fullmatch(f"{STAMP} --> {STAMP}", lines[1])
        if not match:
            raise ValueError("Invalid caption time")
        start = milliseconds(match.groups()[:4])
        end = milliseconds(match.groups()[4:])
        if (start != (captions[-1].end if captions else 0) or end <= start
                or start % (1000 // FPS) or end % (1000 // FPS)):
            raise ValueError("Captions must cover the film on frame boundaries")
        if not lines[2] or UNWANTED.search(lines[2]):
            raise ValueError("Invalid caption text")
        captions.append(Caption(start, end, lines[2]))
    if captions[-1].end > 120_000:
        raise ValueError("The film exceeds two minutes")
    return captions


def read_events(path):
    events = json.loads(path.read_text(encoding="utf-8"))
    previous = 0
    if not isinstance(events, list) or not events:
        raise ValueError("No terminal capture")
    for event in events:
        if not isinstance(event, list) or len(event) != 2:
            raise ValueError("Invalid terminal event")
        second, chunk = event
        if (type(second) not in (int, float) or not math.isfinite(second)
                or second < previous or not isinstance(chunk, str)
                or any(not char.isprintable() and char not in "\r\n\t\b" for char in chunk)):
            raise ValueError("Invalid terminal event")
        previous = second
    if UNWANTED.search("".join(chunk for _, chunk in events)):
        raise ValueError("Blocked text in the terminal capture")
    return events


def proof_frames(events, duration):
    raw = "".join(chunk for _, chunk in events)
    opening = "".join(chunk for second, chunk in events if second < min(10, duration))
    lead = re.search(r"(?m)^QNX# uname -a\r?\nQNX [^\r\n]+\r?$", opening)
    check = re.search(r"(?m)^state ([1-9][0-9]*) CHECKING\r?$", opening)
    if not lead or not check or lead.end() >= check.start() or raw.count("QNX# uname -a") != 1:
        raise ValueError("Show the guest and the fall check in the first 10 seconds")
    incident = check[1]
    recovery = re.search(
        rf"(?m)^Vision paused\r?$.*?^state {incident} ALERT_FAMILY\r?$"
        rf".*?^alert {incident} FAMILY\r?$", raw[check.end():], re.DOTALL,
    )
    if not recovery:
        raise ValueError("Show the pause and family alert for the same incident")
    recovery_end = check.end() + recovery.end()
    if recovery_end > len(opening):
        raise ValueError("Show the family alert in the first 10 seconds")
    receipt = re.search(rf'(?m)^\{{"sw-{incident}-1": 1\}}\r?$', raw[recovery_end:])
    if not receipt:
        raise ValueError("The local relay receipt is missing")
    if events[-1][0] >= duration:
        raise ValueError("The terminal recording runs past the last caption")

    def frame_after(offset):
        for second, chunk in events:
            offset -= len(chunk)
            if offset <= 0:
                # Leave one complete frame after the receipt arrives.
                return math.ceil(second * FPS) + 1
        raise ValueError("Missing terminal receipt")

    frames = {
        "01-opening": frame_after(check.end()),
        "02-alert": frame_after(recovery_end),
        "03-receipt": frame_after(recovery_end + receipt.end()),
    }
    if frames["02-alert"] >= 10 * FPS:
        raise ValueError("Show the family alert in the first 10 seconds")
    if any(frame >= duration * FPS for frame in frames.values()):
        raise ValueError("Leave time to show each receipt")
    return frames


def load(capture, captions):
    events = read_events(capture)
    captions = read_captions(captions)
    duration = captions[-1].end / 1000
    return events, captions, proof_frames(events, duration)
