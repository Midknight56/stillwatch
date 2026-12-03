# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Summarize and check the observed Stillwatch fall and relay records."""
import csv
from math import ceil
from statistics import median
import sys


def summarize(path, count, setting):
    with open(path, newline="") as stream:
        rows = list(csv.DictReader(stream))
    if (len(rows) != count or len({row["incident"] for row in rows}) != count or
            any(row["setting"] != setting or int(row["trial"]) != index
                for index, row in enumerate(rows, 1))):
        raise ValueError("missing or repeated incidents")

    times = []
    late = 0
    for row in rows:
        busy, fall, stopped, deadline, start, end = (int(row[field]) for field in
                                                    ("busy_since_ms", "fall_ms", "vision_stopped_ms",
                                                     "deadline_ms", "spin_start_ms", "spin_end_ms"))
        if (not 5000 <= deadline - fall < 5500 or
                not busy <= fall <= stopped < start < deadline < fall + 5750 < end):
            raise ValueError("invalid answer wait or workload interval")
        if row["receipt_ms"]:
            receipt, elapsed = int(row["receipt_ms"]), int(row["elapsed_ms"])
            if receipt < deadline or receipt - fall != elapsed:
                raise ValueError("invalid alert time")
            if setting == "release" and not start <= receipt < end:
                raise ValueError("release receipt outside the workload")
            times.append(elapsed)
            late += elapsed > 5750
        elif row["elapsed_ms"]:
            raise ValueError("elapsed time has no receipt")

    missing = count - len(times)
    print(f"T9 {setting}: {count - late - missing} of {count} alerts by 5750 ms. "
          f"{late} late, {missing} missing.")
    if times:
        times.sort()
        print(f"T9 {setting} fall to local family relay in ms: median {median(times):g}, "
              f"99th percentile {times[ceil(len(times) * 0.99) - 1]}, highest {times[-1]}.")
    return late + missing


def main(mode, count, work):
    print("T9 answer window 5000 ms. Receipt margin 750 ms. Workload priority 16.")
    if mode != "release":
        failures = summarize(f"{work}/low.csv", count, "low")
        if failures:
            print("FAIL T9 low guard missed the family receipt limit")
        else:
            print("FAIL T9 low guard control did not show contention")
        if mode == "low" or not failures:
            return 1
    if summarize(f"{work}/release.csv", count, "release"):
        print("FAIL T9 release guard missed the family receipt limit")
        return 1
    print("PASS T9 release guard met the family receipt limit")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1], int(sys.argv[2]), sys.argv[3]))
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"FAIL T9 invalid receipt: {error}")
