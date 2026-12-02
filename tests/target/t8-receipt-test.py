# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Require a thousand loaded falls and check every observed countdown."""
import csv
from pathlib import Path
import subprocess
import sys
import tempfile


FIELDS = ("trial", "guest", "incident", "answer_ms", "error_ms", "camera_frames",
          "vision_reports", "last_report_age_ms")


def receipt(path, unloaded_error, missing):
    with path.open("w", newline="", encoding="ascii") as record:
        writer = csv.writer(record)
        writer.writerow(FIELDS)
        for guest in range(1, 5):
            attempts = 251 if guest == 1 else 250
            if guest == 4 and missing:
                attempts -= 1
            for incident in range(1, attempts + 1):
                trial = (guest - 1) * 300 + incident
                extra = guest == incident == 1
                writer.writerow((trial, guest, incident, 5000, unloaded_error if extra else 2,
                                 30 if extra else 75, 14, 100))


def check():
    validator = Path(__file__).with_name("t8-receipt.py")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "receipt.csv"
        for label, error, missing, expected in (
            ("complete", 100, False, "PASS T8 1000 falls"),
            ("unloaded late", 101, False, "1 falls outside countdown limits"),
            ("incomplete", 100, True, "999 of 1000 falls under vision load"),
        ):
            receipt(path, error, missing)
            result = subprocess.run([sys.executable, "-B", str(validator), str(path), "0", "0"],
                                    text=True, capture_output=True, check=False)
            output = result.stdout + result.stderr
            assert (result.returncode == 0) == (label == "complete") and expected in output, (
                f"{label} receipt check failed\n{output}")
    print("PASS T8 requires 1000 loaded falls and checks countdowns on extra falls")


if __name__ == "__main__":
    check()
