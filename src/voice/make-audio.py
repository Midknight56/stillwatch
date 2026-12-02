# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
import runpy
import subprocess
from pathlib import Path

voice = Path(__file__).resolve().parent
audio = voice / "audio"
audio.mkdir(exist_ok=True)
for index, sentence in enumerate(runpy.run_path(str(voice / "sw-voice"))["QUESTIONS"], 1):
    speech = subprocess.check_output(["espeak-ng", "-v", "en-us", "-s", "150", "--stdout", sentence])
    subprocess.run(["sox", "-t", "wav", "-", "-r", "48000", "-c", "2", "-b", "16",
                    str(audio / f"question{index}.wav"), "pad", "0.15", "0.30"],
                   input=speech, check=True)
