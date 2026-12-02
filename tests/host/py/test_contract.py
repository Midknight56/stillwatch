# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src/common"))
import sw_msgs as sw


class ContractTest(unittest.TestCase):
    def test_c_records_match_python_byte_for_byte(self):
        subprocess.run(["make", "-s", "build/host/wire_sample"], cwd=ROOT, check=True)
        codes = bytes((sw.STANDING, sw.SITTING, sw.LYING, sw.UNKNOWN, sw.NO_OBJECT,
                       sw.CUP, sw.PHONE, sw.BOOK, sw.NORMAL, sw.UNCERTAIN, sw.CHECKING,
                       sw.ALERT_FAMILY, sw.ALERT_CONTACT, sw.NO_ALERT, sw.FAMILY,
                       sw.CONTACT, sw.NONE, sw.FINE, sw.HELP, sw.ACK, sw.FRAME,
                       sw.REPORT, sw.STATE, sw.ALERT, sw.ANSWER, sw.VERSION))
        points = [1, 1000] + [0, 0] * 31 + [999, 2]
        report = sw.REPORT_RECORD.pack(152, sw.REPORT, sw.VERSION, 42, 9876543210,
                                       sw.LYING, 1, sw.CUP, 85, *points)
        expected = (
            codes + sw.FRAME_RECORD.pack(24, sw.FRAME, sw.VERSION, 42, 101, 12345, 640, 480)
            + report + sw.STATE_RECORD.pack(192, sw.STATE, sw.VERSION, 7, 102, 8, 120,
                                            sw.CHECKING, report)
            + sw.ALERT_RECORD.pack(32, sw.ALERT, sw.VERSION, 9, 103, 8, sw.FAMILY)
            + sw.ANSWER_RECORD.pack(32, sw.ANSWER, sw.VERSION, 10, 104, 8, sw.HELP))
        self.assertEqual(subprocess.check_output([ROOT / "build/host/wire_sample"]), expected)
