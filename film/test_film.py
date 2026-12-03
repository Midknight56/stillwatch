# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Test the product film without starting a guest or opening a window."""

from array import array
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave

from PIL import Image, ImageDraw, ImageFont


FILM = Path(__file__).resolve().parent
ROOT = FILM.parent


class FilmTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.terminal = self.work / "terminal.json"
        self.phone = self.work / "phone.json"
        self.captions = self.work / "captions.srt"
        self.output = self.work
        shutil.copy(ROOT / "evidence/film/captions.srt", self.captions)
        self.events = [
            [0, "QNX# uname -a\r\nQNX example 8.0 x86_64\r\n"],
            [0.4, "QNX# sh /tmp/stillwatch-film/demo.sh\r\nStarting Stillwatch\r\n"],
            [3.3, "report 2 LYING\r\nstate 1 CHECKING\r\n"],
            [3.5, "Question playback started\r\n"],
            [7.1, "Vision process exited\r\n"],
            [7.2, "Answer countdown: 1 s\r\n"],
            [8.4, "state 1 ALERT_FAMILY\r\nAnswer deadline met\r\nalert 1 FAMILY\r\n"],
            [9.0, "Local family alert receipt: incident 1\r\n"],
            [15, "Local alert acknowledged: incident 1\r\n"],
            [19.2, "state 2 CHECKING\r\n"],
            [21.5, "state 0 UNKNOWN\r\nGuard closed incident 2\r\n"],
            [34.1, "state 3 CHECKING\r\n"],
            [39.2, "state 3 ALERT_FAMILY\r\n"],
            [46.2, "state 3 ALERT_CONTACT\r\n"],
            [47.3, "Local inbox: incident 3\r\nTo: sam@example.com\r\n"
                   "Subject: Stillwatch alert\r\nThe family did not answer a Stillwatch alert.\r\n"],
            [55.0, "QNX# "],
        ]
        self.frames = [
            [0, "phone/0000.png", "Unknown", "", ""],
            [3.5, "phone/0001.png", "Checking", "1", ""],
            [8.8, "phone/0002.png", "Family alert", "1", ""],
            [19.5, "phone/0003.png", "Checking", "2", ""],
            [21.8, "phone/0004.png", "Unknown", "", "Your OK was received."],
            [34.6, "phone/0005.png", "Checking", "3", "Your OK was received."],
            [46.8, "phone/0006.png", "Emergency contact alert", "3", "Your OK was received."],
            [55.5, "phone/0007.png", "Emergency contact alert", "3", "Your OK was received."],
        ]
        (self.work / "phone").mkdir()
        face = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 26)
        for _, frame, phase, incident, feedback in self.frames:
            image = Image.new("RGB", (430, 590), "white")
            draw = ImageDraw.Draw(image)
            draw.text((30, 20), "Stillwatch", font=face, fill="black")
            draw.text((30, 100), phase, font=face, fill="black")
            if incident:
                draw.text((30, 150), f"Incident {incident}", font=face, fill="black")
            draw.text((30, 200), feedback, font=face, fill="black")
            image.save(self.work / frame)
        self.gate = self.work / "gate"
        self.gate.mkdir()
        for report in (ROOT / "evidence").glob("gate-*.md"):
            shutil.copy(report, self.gate)
        self.save_receipts()
        self.save_audio()


    def save_receipts(self):
        self.terminal.write_text(json.dumps(self.events), encoding="utf-8")
        self.phone.write_text(json.dumps(self.frames), encoding="utf-8")

    def save_audio(self, loud=True):
        silence = struct.pack("<h", 0)
        tone = array("h", [5000, -5000] * 8000).tobytes() if loud else silence * 16000
        with wave.open(str(self.work / "guest.wav"), "wb") as track:
            track.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            track.writeframes(silence * 4000 + tone + silence * 32000)

    def run_step(self, name, *args):
        return subprocess.run(
            [sys.executable, "-B", FILM / f"{name}.py", *args],
            capture_output=True, text=True, timeout=100,
        )

    def render(self):
        return self.run_step("render", self.terminal, self.captions, self.output)

    def assert_rejected(self, message):
        self.save_receipts()
        result = self.render()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)

    def test_render_and_check_split_screen_sound_receipts_and_gate(self):
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_step("check", self.terminal, self.captions, self.output)
        self.assertEqual(result.returncode, 0, result.stderr)
        for stem in ("01-opening", "02-question", "03-recovery", "04-phone-ok",
                     "05-inbox", "06-gate"):
            self.assertTrue((self.output / f"{stem}.png").is_file(), stem)
        (self.output / "04-phone-ok.png").write_bytes(
            (self.output / "01-opening.png").read_bytes()
        )
        result = self.run_step("check", self.terminal, self.captions, self.output)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("differs from the film", result.stderr)

    def test_rejects_a_phone_alert_after_the_opening(self):
        self.frames[2][0] = 10.1
        self.assert_rejected("phone alert in the first 10 seconds")

    def test_rejects_a_recovery_alert_for_a_different_incident(self):
        self.events[6][1] = self.events[6][1].replace("alert 1", "alert 2")
        self.assert_rejected("same incident")

    def test_rejects_missing_phone_ok(self):
        self.frames[4][4] = ""
        self.assert_rejected("phone OK")

    def test_rejects_mail_from_another_incident(self):
        self.events[-2][1] = self.events[-2][1].replace("inbox: incident 3", "inbox: incident 9")
        self.assert_rejected("local inbox")

    def test_rejects_silent_guest_wav(self):
        self.save_audio(loud=False)
        self.assert_rejected("no audible question")

    def test_rejects_missing_gate_receipts(self):
        for report in self.gate.glob("*"):
            report.unlink()
        self.assert_rejected("gate receipts")
