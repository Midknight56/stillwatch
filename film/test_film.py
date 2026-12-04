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

from layout import SETUP_SIZE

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
            [10.1, "Vision process exited\r\n"],
            [10.2, "Guard killed with SIGKILL: PID 42\r\n"
                   "slm: Component 'sw-guard': repair restart\r\n"
                   "Launch monitor restarted guard: PID 43\r\n"
                   "Guard reloaded journal: incident 1\r\n"
                   "Answer countdown: 2 s\r\n"],
            [12.6, "state 1 ALERT_FAMILY\r\nAnswer deadline met: saved wait 7 s\r\nalert 1 FAMILY\r\n"],
            [12.8, "Local family alert receipt: incident 1\r\n"],
            [15, "Local alert acknowledged: incident 1\r\n"],
            [19.2, "state 2 CHECKING\r\n"],
            [21.5, "state 0 UNKNOWN\r\nGuard closed incident 2\r\n"],
            [34.1, "state 3 CHECKING\r\n"],
            [39.2, "state 3 ALERT_FAMILY\r\n"],
            [46.2, "state 3 ALERT_CONTACT\r\n"],
            [47.3, "Local inbox: incident 3\r\nTo: sam@home.local\r\n"
                   "Subject: Stillwatch alert\r\nThe family did not answer a Stillwatch alert.\r\n"],
            [55.0, "QNX# "],
        ]
        self.frames = [
            [0, "phone/0000.png", "Unknown", "", "", "No pose yet", ""],
            [2.2, "phone/0008.png", "Normal", "", "", "Standing", "1"],
            [3.5, "phone/0001.png", "Checking", "1", "", "Lying", "2"],
            [10.3, "phone/0009.png", "Checking", "1", "", "Lying", "2"],
            [12.7, "phone/0002.png", "Family alert", "1", "", "Lying", "2"],
            [19.5, "phone/0003.png", "Checking", "2", "", "Lying", "2"],
            [21.8, "phone/0004.png", "Unknown", "", "Your OK was received.", "Lying", "2"],
            [34.6, "phone/0005.png", "Checking", "3", "", "Lying", "2"],
            [46.8, "phone/0006.png", "Emergency contact alert", "3", "", "Lying", "2"],
            [55.5, "phone/0007.png", "Emergency contact alert", "3", "", "Lying", "2"],
        ]
        (self.work / "phone").mkdir()
        face = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 26)
        for _, frame, phase, incident, feedback, *_ in self.frames:
            image = Image.new("RGB", (430, 590), "white")
            draw = ImageDraw.Draw(image)
            draw.text((30, 20), "Stillwatch", font=face, fill="black")
            draw.text((30, 100), phase, font=face, fill="black")
            if incident:
                draw.text((30, 150), f"Incident {incident}", font=face, fill="black")
            draw.text((30, 200), feedback, font=face, fill="black")
            image.save(self.work / frame)
        image = Image.new("RGB", SETUP_SIZE, "white")
        draw = ImageDraw.Draw(image)
        for index, label in enumerate(("Home setup", "Room zones", "Contacts", "Quiet hours", "Answer wait")):
            draw.text((30, 20 + 80 * index), label, font=face, fill="black")
        image.save(self.work / "setup.png")
        (self.work / "camera").mkdir()
        for index in range(200):
            Image.new("RGB", (300, 300), (40 + index % 50, 90, 70)).save(self.work / "camera" / f"{index:04d}.png")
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
        for stem in ("01-opening", "02-recovery", "03-phone-ok", "04-inbox",
                     "05-setup", "06-gate"):
            self.assertTrue((self.output / f"{stem}.png").is_file(), stem)
        (self.output / "03-phone-ok.png").write_bytes(
            (self.output / "01-opening.png").read_bytes()
        )
        result = self.run_step("check", self.terminal, self.captions, self.output)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("differs from the film", result.stderr)

    def write_narration(self, ends):
        stamp = lambda ms: f"00:{ms // 60000:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
        starts = [0] + ends[:-1]
        (self.work / "narration.srt").write_text("\n\n".join(
            f"{i}\n{stamp(a)} --> {stamp(b)}\nSpoken line {i}." for i, (a, b) in enumerate(zip(starts, ends), 1)),
            encoding="utf-8")

    def test_narration_lines_show_in_the_text_bar(self):
        from timeline import read_captions

        edges = [caption.end for caption in read_captions(self.captions)]
        self.write_narration(sorted(set(edges + [4000, 25000, 44000])))
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_step("check", self.terminal, self.captions, self.output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.write_narration([4000] + [edge + 500 for edge in edges[:-1]] + [edges[-1]])
        result = self.render()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("scene edge", result.stderr)

    def test_rejects_a_phone_alert_after_recovery(self):
        self.frames[4][0] = 18.1
        self.assert_rejected("phone alert in the recovery scene")

    def test_requires_guard_recovery_receipts(self):
        from timeline import proof_times

        original = self.events[5][1]
        for line, replacement, message in (
            ("Guard killed with SIGKILL: PID 42\r\n", "", "Show the guard kill"),
            ("slm: Component 'sw-guard': repair restart\r\n", "", "Show the launch monitor repair log"),
            ("Launch monitor restarted guard: PID 43\r\n", "", "Show the launch monitor restart"),
            ("Launch monitor restarted guard: PID 43", "Launch monitor restarted guard: PID 42",
             "replacement guard"),
            ("Guard reloaded journal: incident 1", "Guard reloaded journal: incident 2",
             "journal reload for the same incident"),
        ):
            with self.subTest(line=line, replacement=replacement):
                self.events[5][1] = original.replace(line, replacement)
                with self.assertRaisesRegex(ValueError, message):
                    proof_times(self.events, self.frames)

    def test_rejects_the_old_vision_only_take(self):
        from timeline import proof_times

        self.events[4:8] = [
            [7.1, "Vision process exited\r\n"],
            [7.2, "Answer countdown: 1 s\r\n"],
            [8.4, "state 1 ALERT_FAMILY\r\nAnswer deadline met\r\nalert 1 FAMILY\r\n"],
            [9.0, "Local family alert receipt: incident 1\r\n"],
        ]
        del self.frames[3]
        self.frames[3][0] = 8.8
        with self.assertRaisesRegex(ValueError, "Show the guard kill"):
            proof_times(self.events, self.frames)
        self.save_receipts()
        result = self.run_step("check", self.terminal, self.captions, self.output)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Show the guard kill", result.stderr)

    def test_requires_phone_check_through_recovery(self):
        from timeline import proof_times

        self.frames[3][3] = "2"
        with self.assertRaisesRegex(ValueError, "phone check through the guard restart"):
            proof_times(self.events, self.frames)

    def test_opening_keeps_the_question_on_the_live_clock(self):
        from timeline import load

        plan = load(self.terminal, self.captions)
        self.assertEqual(plan.question_at, 3.5)
        self.assertLess(plan.question_at + plan.question.seconds, 10)

    def test_requires_the_local_setup_capture(self):
        (self.work / "setup.png").unlink(missing_ok=True)
        self.assert_rejected("setup.png")

    def test_rejects_an_opening_without_a_standing_pose(self):
        self.frames[1][-1] = ""
        self.assert_rejected("standing pose before the fall")

    def test_rejects_a_fall_without_a_newer_camera_picture(self):
        self.frames[1][-1] = "2"
        self.assert_rejected("standing pose before the fall")

    def test_rejects_a_recovery_alert_for_a_different_incident(self):
        self.events[6][1] = self.events[6][1].replace("alert 1", "alert 2")
        self.assert_rejected("same incident")

    def test_rejects_missing_phone_ok(self):
        self.frames[6][4] = ""
        self.assert_rejected("phone OK")

    def spoken_receipts(self):
        self.events[10:11] = [
            [20.0, "Recorded reply placed: incident 2\r\n"],
            [24.5, "Answer FINE: incident 2\r\nstate 0 NORMAL\r\n"
                   "Guard closed incident 2\r\n"],
        ]
        self.frames[6][0] = 24.8
        self.frames[6][2:5] = ["Normal", "", ""]
        path = self.work / self.frames[6][1]
        face = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 26)
        image = Image.new("RGB", (430, 590), "white")
        draw = ImageDraw.Draw(image)
        draw.text((30, 20), "Stillwatch", font=face, fill="black")
        draw.text((30, 100), "Normal", font=face, fill="black")
        image.save(path)
        self.save_receipts()
        with wave.open(str(self.work / "spoken-reply.wav"), "wb") as track:
            track.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            track.writeframes(array("h", [3000, 0, -3000, 0] * 4000).tobytes())

    def test_spoken_scene_renders_and_checks(self):
        self.spoken_receipts()
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_step("check", self.terminal, self.captions, self.output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.output / "03-spoken-ok.png").is_file())

    def test_spoken_scene_requires_the_same_incident_and_normal_without_a_tap(self):
        self.spoken_receipts()
        for old, new, message in (
            ("Recorded reply placed: incident 2", "Recorded reply placed: incident 1", "recorded reply"),
            ("Answer FINE: incident 2", "Answer HELP: incident 2", "FINE"),
            ("Answer FINE: incident 2", "Answer FINE: incident 1", "FINE"),
            ("state 0 NORMAL", "state 0 UNKNOWN", "Normal"),
        ):
            with self.subTest(new=new):
                original = [event[1] for event in self.events]
                for event in self.events:
                    event[1] = event[1].replace(old, new)
                self.save_receipts()
                result = self.run_step("check", self.terminal, self.captions, self.output)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                for event, line in zip(self.events, original):
                    event[1] = line
        for phase, feedback in (("Unknown", ""), ("Normal", "Your OK was received.")):
            with self.subTest(phase=phase, feedback=feedback):
                self.frames[6][2:5] = [phase, "", feedback]
                self.save_receipts()
                result = self.run_step("check", self.terminal, self.captions, self.output)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Normal", result.stderr)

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
