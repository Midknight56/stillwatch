# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Check the host fixture through the public demo command."""

import json
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import time
import unittest
from urllib.request import urlopen


class DemoTest(unittest.TestCase):
    def test_watch_a_fall_and_alert_on_the_family_page(self):
        root = Path(__file__).resolve().parents[1]
        with subprocess.Popen(["make", "demo"], cwd=root, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, start_new_session=True, bufsize=0) as demo:
            output = b""
            match = None
            try:
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    if not select.select([demo.stdout], [], [], 0.2)[0]:
                        continue
                    line = demo.stdout.readline()
                    output += line
                    match = re.search(rb"Family page: (http://127\.0\.0\.1:\d+/)", line)
                    if match or not line:
                        break
                self.assertTrue(match, output.decode())
                url = match[1].decode()
                with urlopen(url, timeout=2) as response:
                    self.assertIn(b"Stillwatch", response.read())
                states = set()
                pictured = False
                fell = False
                while time.monotonic() < deadline:
                    with urlopen(url + "api/state", timeout=2) as response:
                        snapshot = json.load(response)
                    states.add(snapshot["state"])
                    if snapshot["state"] == "Checking":
                        fell = fell or snapshot["pose"]["fall"]
                        self.assertGreater(sum(point is not None for point in snapshot["pose"]["points"]), 4)
                        # The family page shows the camera picture that came with the fall report.
                        with urlopen(url + "api/camera.jpg", timeout=2) as response:
                            self.assertEqual(response.headers["Content-Type"], "image/jpeg")
                            self.assertTrue(response.read().startswith(b"\xff\xd8"))
                        pictured = True
                    if states >= {"Normal", "Checking", "Family alert"}:
                        break
                    time.sleep(0.15)
                self.assertLessEqual({"Normal", "Checking", "Family alert"}, states)
                self.assertTrue(pictured, "the fall report brought no camera picture")
                self.assertTrue(fell, "no fall report was seen during the check")
            finally:
                if demo.poll() is None:
                    os.killpg(demo.pid, signal.SIGINT)
                    demo.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
