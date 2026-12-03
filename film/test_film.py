# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Exercise the film commands with a tiny invented recording."""

from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest


FILM = Path(__file__).resolve().parent


class FilmTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.capture = self.work / "terminal.json"
        self.captions = self.work / "captions.srt"
        self.output = self.work / "output"
        self.events = [
            [0.0, "QNX# uname -a\r\nQNX example 8.0 x86_64\r\n"],
            [0.2, "QNX# sh /tmp/demo\r\nstate 1 CHECKING\r\n"],
            [0.6, "Vision paused\r\n"],
            [1.2, "state 1 ALERT_FAMILY\r\nalert 1 FAMILY\r\n"],
            [2.0, 'Local family alert receipt\r\n{"sw-1-1": 1}\r\nQNX# '],
        ]
        self.write_capture()
        self.captions.write_text(
            "1\n00:00:00,000 --> 00:00:01,000\nA scripted fall starts a check.\n\n"
            "2\n00:00:01,000 --> 00:00:03,000\nThe guard raises the alert.\n",
            encoding="utf-8",
        )

    def write_capture(self):
        self.capture.write_text(json.dumps(self.events), encoding="utf-8")

    def run_step(self, name):
        return subprocess.run(
            [sys.executable, "-B", FILM / f"{name}.py",
             self.capture, self.captions, self.output],
            capture_output=True, text=True, timeout=35,
        )

    def assert_pass(self, name):
        result = self.run_step(name)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_render_and_check(self):
        self.assert_pass("render")
        self.assert_pass("check")
        self.assertTrue((self.output / "stillwatch.mp4").is_file())
        self.assertTrue((self.output / "01-opening.png").is_file())
        self.assertTrue((self.output / "02-alert.png").is_file())
        self.assertTrue((self.output / "03-receipt.png").is_file())

    def test_rejects_alert_from_a_different_incident(self):
        self.events[-2][1] = self.events[-2][1].replace("alert 1", "alert 2")
        self.write_capture()
        result = self.run_step("render")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("same incident", result.stderr)

    def test_check_rejects_a_replaced_still(self):
        self.assert_pass("render")
        (self.output / "02-alert.png").write_bytes(
            (self.output / "01-opening.png").read_bytes()
        )
        result = self.run_step("check")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("differs from the film", result.stderr)

    def test_rejects_late_opening(self):
        for event in self.events[1:]:
            event[0] += 10
        self.write_capture()
        result = self.run_step("render")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("first 10 seconds", result.stderr)

    def test_rejects_a_missing_relay_receipt(self):
        self.events.pop()
        self.write_capture()
        result = self.run_step("render")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("local relay receipt", result.stderr)
