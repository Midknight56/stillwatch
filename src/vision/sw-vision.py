# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Read private camera frames, write local pose reports and the family page's camera picture."""
import argparse
import csv
import errno
import os
import time
import sw_msgs as sw

POSTURES = {"STANDING": sw.STANDING, "SITTING": sw.SITTING,
            "LYING": sw.LYING, "UNKNOWN": sw.UNKNOWN}
OBJECTS = {"NO_OBJECT": sw.NO_OBJECT, "CUP": sw.CUP, "PHONE": sw.PHONE, "BOOK": sw.BOOK}
FRESH_MS = 2000
PICTURE_MS = 500


def scripted(path):
    with open(path, newline="") as script, open(sw.FRAME_FIFO, "rb") as frames:
        rows = iter(csv.DictReader(script))
        guard = sw.open_device(sw.DEVICE, os.O_WRONLY)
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


def close_guard(fd):
    try:
        os.close(fd)
    except OSError as error:
        if error.errno != errno.EBADF:
            raise


def live(config, device, picture_path=sw.CAMERA_PICTURE):
    # Scripted playback needs only the standard library and the record layout.
    from frame_slot import FrameSlot, newest_notes
    from io import BytesIO
    from PIL import Image
    from camera_picture import picture, store
    from pose_vision import PoseVision, pack_report

    with PoseVision(config) as vision, open(sw.FRAME_FIFO, "rb", buffering=0) as frames:
        with FrameSlot() as slot:
            guard = sw.open_device(device, os.O_WRONLY)
            try:
                previous = (-1, -1)
                pictured = -PICTURE_MS
                for note in newest_notes(frames.fileno()):
                    _, _, _, seq, stamp, _, width, height = sw.FRAME_RECORD.unpack(note)
                    if (stamp, seq) <= previous:
                        continue
                    if device == sw.DEVICE and not fresh(stamp):
                        continue
                    jpeg = slot.copy(note)
                    if jpeg is None:
                        continue
                    previous = (stamp, seq)
                    observed = vision.observe(jpeg, (width, height), stamp)
                    report = pack_report(seq, stamp, observed)
                    # The family page shows this frame and the points vision found on it.
                    points = getattr(observed, "points", None)
                    if picture_path and points and (
                            getattr(observed, "fall", False) or stamp - pictured >= PICTURE_MS):
                        try:
                            store(picture(Image.open(BytesIO(jpeg)), points), picture_path)
                            pictured = stamp
                        except (OSError, ValueError):
                            pass  # A missing picture never holds up a pose report.
                    if device != sw.DEVICE or fresh(stamp):
                        if guard is None:
                            guard = sw.open_device(device, os.O_WRONLY)
                        try:
                            if os.write(guard, report) != sw.REPORT_RECORD.size:
                                raise OSError("incomplete report")
                        except OSError as error:
                            if device != sw.DEVICE:
                                raise
                            if error.errno in (errno.EBADF, errno.ENODEV, errno.ENXIO):
                                close_guard(guard)
                                guard = None
                            elif error.errno != errno.EINVAL or fresh(stamp):
                                raise
            finally:
                if guard is not None:
                    close_guard(guard)


def fresh(stamp):
    return 0 <= time.monotonic_ns() // 1_000_000 - stamp < FRESH_MS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("script", nargs="?", help="scripted playback CSV")
    mode.add_argument("--config", help="local room setup JSON")
    parser.add_argument("--report-device", default=sw.DEVICE, help="local pose report destination")
    parser.add_argument("--picture", default=sw.CAMERA_PICTURE, help="family page camera picture file")
    args = parser.parse_args()
    if args.script:
        scripted(args.script)
    else:
        live(args.config, args.report_device, args.picture)


if __name__ == "__main__":
    main()
