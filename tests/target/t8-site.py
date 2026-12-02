# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Mark one live pose report as a fall when the countdown test asks for it."""
from dataclasses import replace
from pathlib import Path
import sys


if Path(sys.argv[0]).name == "sw-vision.py":
    sys.path.insert(0, "/tmp/stillwatch")
    import pose_vision
    import sw_msgs as sw

    original = pose_vision.pack_report
    request = Path("/tmp/t8/fall-request")

    def pack_report(sequence, stamp, result):
        if result.posture == sw.STANDING and result.confidence >= 60:
            try:
                request.unlink()
            except FileNotFoundError:
                pass
            else:
                result = replace(result, posture=sw.LYING, fall=True)
        return original(sequence, stamp, result)

    pose_vision.pack_report = pack_report
