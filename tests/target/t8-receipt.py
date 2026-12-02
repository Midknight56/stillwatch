# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Check a complete record of Stillwatch answer deadlines under vision load."""
import csv
from pathlib import Path
import sys


INCIDENTS = 1000
PER_GUEST = 250
ANSWER_MS = 5000
MAX_LATE_MS = 100
MIN_CAMERA_FRAMES = 60
MAX_CAMERA_FRAMES = 90
MIN_VISION_REPORTS = 10
MAX_VISION_GAP_MS = 500
FIELDS = ("trial", "guest", "incident", "answer_ms", "error_ms", "camera_frames",
          "vision_reports", "last_report_age_ms")


def check_window(trial, answer_ms, error, captures, reports, age):
    if answer_ms != ANSWER_MS or not 0 <= error <= MAX_LATE_MS:
        raise ValueError(f"fall {trial} has answer window {answer_ms} ms and countdown error {error} ms")
    if (not MIN_CAMERA_FRAMES <= captures <= MAX_CAMERA_FRAMES or reports < MIN_VISION_REPORTS
            or not 0 <= age <= MAX_VISION_GAP_MS):
        raise ValueError(f"fall {trial} lacks live vision load: {captures} camera frames, "
                         f"{reports} vision reports, last report {age} ms old")


def limits(start):
    print(f"T8 limits at {start} active test machines: {INCIDENTS} falls, a {ANSWER_MS} ms answer window, "
          f"and 0 to {MAX_LATE_MS} ms countdown error on every fall", flush=True)
    print(f"Each fall requires {MIN_CAMERA_FRAMES} to {MAX_CAMERA_FRAMES} camera frames, "
          f"at least {MIN_VISION_REPORTS} vision reports, and a report within {MAX_VISION_GAP_MS} ms of the end",
          flush=True)


def verify(path, start, end):
    guests = f"{start} active at start, {end} active at end"
    if not path.is_file():
        raise ValueError("missing vision load receipt (0 of 1000 incidents)")
    with path.open(newline="", encoding="ascii") as record:
        rows = csv.reader(record)
        if next(rows, None) != list(FIELDS):
            raise ValueError("unexpected receipt fields")
        errors = []
        frames = []
        coverage = []
        failures = []
        previous = 0
        for row in rows:
            trial, guest, incident, answer_ms, error, captures, reports, age = map(int, row)
            if (not previous < trial <= INCIDENTS or
                    (guest - 1) * PER_GUEST + incident != trial or
                    not 1 <= incident <= PER_GUEST):
                raise ValueError(f"invalid or repeated incident at row {len(errors) + 1}")
            previous = trial
            try:
                check_window(trial, answer_ms, error, captures, reports, age)
            except ValueError as invalid:
                failures.append(str(invalid))
            errors.append(error)
            frames.append(captures)
            coverage.append(reports)
    if errors:
        ordered = sorted(errors)
        middle = len(ordered) // 2
        median = (ordered[middle] + ordered[(len(ordered) - 1) // 2]) / 2
        p99 = ordered[(99 * len(ordered) + 99) // 100 - 1]
        print(f"T8 {len(errors)} falls. Countdown error in ms ({guests}): "
              f"lowest {ordered[0]}, median {median:g}, 99th percentile {p99}, highest {ordered[-1]}")
    if len(errors) != INCIDENTS:
        raise ValueError(f"incomplete vision load receipt ({len(errors)} of {INCIDENTS} incidents)")
    if failures:
        raise ValueError(f"{len(failures)} falls outside limits ({guests}). First: {failures[0]}")
    print(f"PASS T8 {len(errors)} falls, at least {min(frames)} camera frames and "
          f"{min(coverage)} vision reports per fall")


if __name__ == "__main__":
    try:
        if sys.argv[1] == "--limits":
            limits(sys.argv[2])
        else:
            verify(Path(sys.argv[1]), *sys.argv[2:])
    except (OSError, ValueError) as error:
        raise SystemExit(f"FAIL T8 {error}")
