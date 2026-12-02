# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Check a complete record of Stillwatch answer deadlines under vision load."""
import csv
from pathlib import Path
import sys


INCIDENTS = 1000
PER_GUEST = 250
MAX_ATTEMPTS = 300
GUESTS = INCIDENTS // PER_GUEST
ANSWER_MS = 5000
MAX_LATE_MS = 100
MIN_CAMERA_FRAMES = 60
MAX_CAMERA_FRAMES = 90
MIN_VISION_REPORTS = 10
MAX_VISION_GAP_MS = 500
FIELDS = ("trial", "guest", "incident", "answer_ms", "error_ms", "camera_frames",
          "vision_reports", "last_report_age_ms")


def under_load(captures, reports, age):
    return (MIN_CAMERA_FRAMES <= captures <= MAX_CAMERA_FRAMES and reports >= MIN_VISION_REPORTS
            and 0 <= age <= MAX_VISION_GAP_MS)


def limits(start):
    print(f"T8 limits at {start} active test machines: {INCIDENTS} falls, a {ANSWER_MS} ms answer window, "
          f"and 0 to {MAX_LATE_MS} ms countdown error on every fall", flush=True)
    print(f"Each fall requires {MIN_CAMERA_FRAMES} to {MAX_CAMERA_FRAMES} camera frames, "
          f"at least {MIN_VISION_REPORTS} vision reports, and a report within {MAX_VISION_GAP_MS} ms of the end",
          flush=True)
    print(f"Each guest may observe up to {MAX_ATTEMPTS} falls to collect {PER_GUEST} under this load. "
          "Every observed countdown must pass.", flush=True)


def spread(errors, label, guests):
    ordered = sorted(errors)
    middle = len(ordered) // 2
    median = (ordered[middle] + ordered[(len(ordered) - 1) // 2]) / 2
    p99 = ordered[(99 * len(ordered) + 99) // 100 - 1]
    print(f"T8 {len(errors)} {label}. Countdown error in ms ({guests}): "
          f"lowest {ordered[0]}, median {median:g}, 99th percentile {p99}, highest {ordered[-1]}")


def verify(path, start, end):
    guests = f"{start} active at start, {end} active at end"
    if not path.is_file():
        raise ValueError("missing vision load receipt (0 of 1000 incidents)")
    with path.open(newline="", encoding="ascii") as record:
        rows = csv.reader(record)
        if next(rows, None) != list(FIELDS):
            raise ValueError("unexpected receipt fields")
        errors = []
        loaded_errors = []
        frames = []
        coverage = []
        failures = []
        observed = [0] * GUESTS
        loaded = [0] * GUESTS
        previous = 0
        for row in rows:
            trial, guest, incident, answer_ms, error, captures, reports, age = map(int, row)
            if (not 1 <= guest <= GUESTS or not previous < trial or
                    (guest - 1) * MAX_ATTEMPTS + incident != trial or
                    incident != observed[guest - 1] + 1 or incident > MAX_ATTEMPTS):
                raise ValueError(f"invalid or repeated incident at row {len(errors) + 1}")
            previous = trial
            observed[guest - 1] += 1
            if answer_ms != ANSWER_MS or not 0 <= error <= MAX_LATE_MS:
                failures.append(f"fall {trial} has answer window {answer_ms} ms and countdown error {error} ms")
            errors.append(error)
            if under_load(captures, reports, age):
                loaded[guest - 1] += 1
                loaded_errors.append(error)
                frames.append(captures)
                coverage.append(reports)
    extra = len(errors) - len(loaded_errors)
    if extra:
        spread(errors, "observed falls", guests)
        print(f"T8 also checked {extra} falls outside the vision load targets")
    if loaded_errors:
        spread(loaded_errors, "falls", guests)
    if failures:
        raise ValueError(f"{len(failures)} falls outside countdown limits ({guests}). First: {failures[0]}")
    if any(count != PER_GUEST for count in loaded):
        raise ValueError(f"{len(loaded_errors)} of {INCIDENTS} falls under vision load. Guest counts {loaded}")
    print(f"PASS T8 {len(loaded_errors)} falls, at least {min(frames)} camera frames and "
          f"{min(coverage)} vision reports per fall")


if __name__ == "__main__":
    try:
        if sys.argv[1] == "--limits":
            limits(sys.argv[2])
        else:
            verify(Path(sys.argv[1]), *sys.argv[2:])
    except (OSError, ValueError) as error:
        raise SystemExit(f"FAIL T8 {error}")
