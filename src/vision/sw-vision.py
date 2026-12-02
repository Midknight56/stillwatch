# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""T0 vision. Each camera note releases one scripted observation."""
import csv
import os
import sys
import sw_msgs as sw

POSTURES = {"STANDING": sw.STANDING, "SITTING": sw.SITTING,
            "LYING": sw.LYING, "UNKNOWN": sw.UNKNOWN}
OBJECTS = {"NO_OBJECT": sw.NO_OBJECT, "CUP": sw.CUP, "PHONE": sw.PHONE, "BOOK": sw.BOOK}


def main(path):
    with open(path, newline="") as script, open(sw.FRAME_FIFO, "rb") as frames:
        rows = iter(csv.DictReader(script))
        guard = os.open(sw.DEVICE, os.O_WRONLY)
        try:
            while True:
                note = frames.read(sw.FRAME_RECORD.size)
                if not note:
                    raise SystemExit("camera disconnected")
                size, kind, version, seq, stamp, length, width, height = sw.FRAME_RECORD.unpack(note)
                if (size, kind, version, length, width, height) != (
                        sw.FRAME_RECORD.size, sw.FRAME, sw.VERSION, 0, 0, 0):
                    raise ValueError("invalid scripted frame")
                row = next(rows, None)
                if row is None:
                    raise ValueError("more frames than scripted observations")
                report = sw.REPORT_RECORD.pack(
                    sw.REPORT_RECORD.size, sw.REPORT, sw.VERSION, seq, stamp,
                    POSTURES[row["posture"]], int(row["fall"]), OBJECTS[row["object"]],
                    int(row["confidence"]), *([sw.MISSING_POINT] * (2 * sw.POINT_COUNT)))
                if os.write(guard, report) != len(report):
                    raise OSError("incomplete report")
        finally:
            os.close(guard)


if __name__ == "__main__":
    main(sys.argv[1])
