# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Test probe imported within the supervised Python processes."""
import importlib.util
import os
from pathlib import Path
import sys
import threading
import time
import types


def hold_frame():
    from frame_slot import FrameSlot

    request = Path("/tmp/t6-vision/hold-lock")
    marker = request.with_name("locked")
    while True:
        time.sleep(0.04)
        if not request.exists():
            continue
        with FrameSlot() as frame:
            if frame.lib.sem_trywait(frame.lock) != 0:
                continue
            try:
                request.unlink(missing_ok=True)
                marker.write_text(str(os.getpid()), encoding="ascii")
                for _ in range(40):
                    if not marker.exists():
                        break
                    time.sleep(0.1)
            finally:
                frame.lib.sem_post(frame.lock)


def use_pose_fixture():
    import sw_msgs as wire

    class Pose:
        def __init__(self, config):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exception):
            pass

        def observe(self, jpeg, size, stamp):
            return None

    def pack(sequence, stamp, observed):
        return wire.REPORT_RECORD.pack(
            wire.REPORT_RECORD.size, wire.REPORT, wire.VERSION, sequence, stamp,
            wire.UNKNOWN, 0, wire.NO_OBJECT, 0, *([wire.MISSING_POINT] * (2 * wire.POINT_COUNT)))

    module = types.ModuleType("pose_vision")
    module.PoseVision, module.pack_report = Pose, pack
    sys.modules[module.__name__] = module


role = {"sw-vision.py": "vision", "sw-voice": "voice", "sw-web": "web"}.get(
    Path(sys.argv[0]).name)
if role:
    root = Path("/tmp/stillwatch")
    sys.path.insert(0, str(root))
    spec = importlib.util.spec_from_file_location("t6_privacy", root / "t6-privacy.py")
    probes = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probes)
    for name, action in (("tcp", probes.tcp), ("frame", probes.frame)):
        status = probes.result(action)
        if name == "frame":
            # The permission probe needs an existing slot.
            for _ in range(40):
                if status != probes.errno.ENOENT:
                    break
                time.sleep(0.05)
                status = probes.result(action)
        path = Path("/tmp", f"t6-{role}", name)
        path.write_text(f"{os.getpid()} {status}\n", encoding="ascii")
    if role == "vision":
        status = probes.result(probes.picture_write)
        Path("/tmp/t6-vision/picture-write").write_text(f"{os.getpid()} {status}\n", encoding="ascii")
    if role == "web":
        def read_picture():
            # Vision may start after web; wait for its picture.
            status = probes.result(probes.picture_read)
            for _ in range(400):
                if status != probes.errno.ENOENT:
                    break
                time.sleep(0.05)
                status = probes.result(probes.picture_read)
            Path("/tmp/t6-web/picture-read").write_text(f"{os.getpid()} {status}\n", encoding="ascii")
        threading.Thread(target=read_picture, daemon=True).start()
    if role == "vision":
        if Path("/tmp/t6-pose-fixture").is_file():
            use_pose_fixture()
        threading.Thread(target=hold_frame, daemon=True).start()
