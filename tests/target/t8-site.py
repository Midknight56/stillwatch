# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Mark one live pose report as a fall when the countdown test asks for it."""
from dataclasses import replace
import os
from pathlib import Path
import sys


if Path(sys.argv[0]).name == "sw-vision.py":
    sys.path.insert(0, "/tmp/stillwatch")
    import pose_vision
    import sw_msgs as sw

    original = pose_vision.pack_report
    original_write = os.write
    request = Path("/tmp/t8/fall-request")
    pending = None

    def pack_report(sequence, stamp, result):
        global pending
        if result.posture == sw.STANDING and result.confidence >= 60 and request.is_file():
            pending = original(sequence, stamp, replace(result, posture=sw.LYING, fall=True))
            return pending
        return original(sequence, stamp, result)

    def write(fd, data):
        global pending
        count = original_write(fd, data)
        # Vision may discard an old report before it reaches the guard.
        if data is pending and count == len(data):
            request.unlink(missing_ok=True)
            pending = None
        return count

    pose_vision.pack_report = pack_report
    os.write = write
