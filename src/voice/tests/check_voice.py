# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Check that a guest capture holds the four recorded questions, in order.

The words check (check_capture.py) passes for any voice that says the right words.
This check compares the loudness shape of the capture with each recorded clip, so the
older machine voice fails it.
"""
from array import array
import math
import sys
import wave
from pathlib import Path

FRAME_MS = 10
MATCH = 0.85


def envelope(path):
    with wave.open(str(path), "rb") as clip:
        if clip.getsampwidth() != 2:
            raise ValueError(f"{path.name} must use 16 bit audio")
        rate, channels = clip.getframerate(), clip.getnchannels()
        samples = array("h", clip.readframes(clip.getnframes()))
    if sys.byteorder != "little":
        samples.byteswap()
    step = rate * FRAME_MS // 1000 * channels
    levels = [math.sqrt(sum(value * value for value in samples[start:start + step]) / step)
              for start in range(0, len(samples) - step + 1, step)]
    top = max(levels, default=0) or 1
    return [level / top for level in levels]


def speech(levels, floor=0.04):
    first = next(index for index, level in enumerate(levels) if level > floor)
    last = len(levels) - next(index for index, level in enumerate(reversed(levels)) if level > floor)
    return levels[first:last]


def correlation(a, b):
    mean_a, mean_b = sum(a) / len(a), sum(b) / len(b)
    top = sum((x - mean_a) * (y - mean_b) for x, y in zip(a, b))
    spread = math.sqrt(sum((x - mean_a) ** 2 for x in a) * sum((y - mean_b) ** 2 for y in b))
    return top / spread if spread else 0.0


def best_match(capture, clip, start):
    # The test trims quiet audio at the end of the capture, so the last question may lose
    # its soft tail. Allow up to a fifth of a clip to be missing at the very end.
    width = len(clip)
    scores = []
    for offset in range(start, len(capture) - width * 4 // 5 + 1):
        part = capture[offset:offset + width]
        scores.append((correlation(part, clip[:len(part)]), offset))
    return max(scores, default=(0.0, start))


def check(capture_path, recorded_dir):
    capture = envelope(capture_path)
    start = 0
    scores = []
    for question in range(1, 5):
        clip = speech(envelope(Path(recorded_dir) / f"recorded-question{question}.wav"))
        score, offset = best_match(capture, clip, start)
        scores.append(score)
        if score < MATCH:
            raise ValueError(f"Question {question} does not match the recorded voice: {score:.2f}")
        start = offset + len(clip)
    return scores


if __name__ == "__main__":
    try:
        found = check(Path(sys.argv[1]), Path(sys.argv[2]))
    except (OSError, ValueError, StopIteration, wave.Error) as error:
        sys.exit(f"FAIL {error}")
    print("PASS the capture holds the four recorded questions in order: "
          + ", ".join(f"{score:.2f}" for score in found))
