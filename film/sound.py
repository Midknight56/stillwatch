# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Keep the first spoken passage from the guest sound card."""

from dataclasses import dataclass
import struct
import wave


@dataclass(frozen=True)
class Question:
    params: tuple
    samples: bytes

    @property
    def seconds(self):
        channels, width, rate = self.params
        return len(self.samples) / (channels * width * rate)

    def place(self, target, second, duration):
        channels, width, rate = self.params
        frame = b"\0" * (channels * width)
        start = round(second * rate)
        tail = round(duration * rate) - start - len(self.samples) // len(frame)
        if tail < 0:
            raise ValueError("The guest question runs past the film")
        with wave.open(str(target), "wb") as stream:
            stream.setparams((*self.params, 0, "NONE", "not compressed"))
            stream.writeframes(frame * start + self.samples + frame * tail)


def first_question(path):
    with wave.open(str(path), "rb") as stream:
        channels, width, rate = params = stream.getparams()[:3]
        if channels not in (1, 2) or width != 2 or not 8000 <= rate <= 96000:
            raise ValueError("Expected 16 bit audio from the guest")
        size = max(1, rate // 50)
        first, last = None, None
        blocks = []
        for block, data in enumerate(iter(lambda: stream.readframes(size), b"")):
            if any(abs(value) >= 192 for (value,) in struct.iter_unpack("<h", data)):
                if first is None:
                    first = block
                last = block
            if first is not None:
                blocks.append(data)
                # Half a second of quiet ends the question; the next prompt follows 0.8 s later.
                if block - last >= 25:
                    break
        if first is None or not 25 <= last - first <= 225:
            raise ValueError("The guest WAV has no audible question of the expected length")
        end = min(len(blocks), last - first + 6)
        return Question(params, b"".join(blocks[:end]))
