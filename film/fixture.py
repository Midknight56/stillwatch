# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Turn camera notes into pose reports for the film and host demo.

A row with body point columns (p0x ... p32y, 0 to 1000) sends those points: the film rows are
copied from real vision results on stock clips (film/stock/build.py). A row without them uses
the fixed joints below. A row with a picture column puts that camera picture where the family
page reads it, just before its report, as vision does.
"""

import csv
import os
from pathlib import Path
import sys

import sw_msgs as wire


STANDING = {
    0: (500, 205), 7: (470, 222), 8: (530, 222),
    11: (440, 315), 12: (560, 312), 13: (408, 408), 14: (583, 409),
    15: (407, 503), 16: (587, 505), 23: (463, 516), 24: (539, 516),
    25: (461, 659), 26: (546, 657), 27: (455, 809), 28: (552, 805),
    31: (434, 837), 32: (576, 827),
}
LYING = {
    0: (203, 650), 7: (221, 629), 8: (221, 671),
    11: (310, 608), 12: (304, 688), 13: (348, 570), 14: (354, 746),
    15: (410, 558), 16: (416, 754), 23: (502, 624), 24: (510, 686),
    25: (648, 639), 26: (639, 723), 27: (782, 652), 28: (777, 740),
    31: (806, 636), 32: (816, 741),
}
POSES = {"STANDING": (wire.STANDING, STANDING), "LYING": (wire.LYING, LYING)}


def report(row, sequence, stamp):
    posture, joints = POSES[row["posture"]]
    missing = (wire.MISSING_POINT,) * 2
    if row.get("p0x") is not None:
        joints = {index: (int(row[f"p{index}x"]), int(row[f"p{index}y"]))
                  for index in range(wire.POINT_COUNT) if row.get(f"p{index}x")}
    points = [value for index in range(wire.POINT_COUNT) for value in joints.get(index, missing)]
    return wire.REPORT_RECORD.pack(
        wire.REPORT_RECORD.size, wire.REPORT, wire.VERSION, sequence, stamp,
        posture, int(row["fall"]), wire.NO_OBJECT, int(row["confidence"]), *points,
    )


def show_picture(row, destination=wire.CAMERA_PICTURE):
    name = row.get("picture")
    if not name:
        return
    here = Path(__file__).resolve().parent
    # The guest keeps the pictures beside this file; the repository keeps them in pictures/.
    source = next(path for path in (here / Path(name).name, here / "pictures" / Path(name).name)
                  if path.is_file())
    data = source.read_bytes()
    temporary = f"{destination}.part"
    Path(temporary).write_bytes(data)
    os.replace(temporary, destination)


def play(path):
    with open(path, newline="") as script, open(wire.FRAME_FIFO, "rb") as frames:
        rows = iter(csv.DictReader(script))
        guard = wire.open_device(wire.DEVICE, os.O_WRONLY)
        try:
            while note := frames.read(wire.FRAME_RECORD.size):
                size, kind, version, sequence, stamp, length, width, height = wire.FRAME_RECORD.unpack(note)
                if (size, kind, version, length, width, height) != (
                        wire.FRAME_RECORD.size, wire.FRAME, wire.VERSION, 0, 0, 0):
                    raise ValueError("Invalid camera note")
                row = next(rows, None)
                if row is None:
                    raise ValueError("More camera notes than fixture poses")
                show_picture(row)
                payload = report(row, sequence, stamp)
                if os.write(guard, payload) != len(payload):
                    raise OSError("Incomplete pose report")
        finally:
            os.close(guard)


if __name__ == "__main__":
    play(sys.argv[1])
