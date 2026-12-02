# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""A discarded or rejected report must leave the test fall pending."""
from dataclasses import dataclass
import errno
import os
from pathlib import Path
import sys
import tempfile
from types import ModuleType
from unittest.mock import patch

import sw_msgs as sw


@dataclass
class Pose:
    posture: int = sw.STANDING
    confidence: int = 90
    fall: bool = False


def pack(sequence, stamp, result):
    return bytes((sequence, stamp, result.posture, result.fall))


def write(fd, data):
    assert fd == 7
    if data[1] == 2:
        raise OSError(errno.EINVAL, "old report")
    return len(data)


def check(source):
    pose = ModuleType("pose_vision")
    pose.pack_report = pack
    with tempfile.TemporaryDirectory() as folder:
        request = Path(folder) / "fall-request"
        request.touch()

        def local_path(path):
            return request if path == "/tmp/t8/fall-request" else Path(path)

        with (patch.dict(sys.modules, {"pose_vision": pose}), patch.object(os, "write", write),
              patch("pathlib.Path", local_path), patch.object(sys, "argv", ["sw-vision.py"]),
              patch.object(sys, "path", list(sys.path))):
            exec(compile(source.read_text(), str(source), "exec"), {})
            assert pose.pack_report(1, 1, Pose())[2:] == bytes((sw.LYING, 1))
            assert request.exists(), "discarded report consumed the fall request"
            try:
                os.write(7, pose.pack_report(2, 2, Pose()))
            except OSError as error:
                assert error.errno == errno.EINVAL
            else:
                raise AssertionError("expected guard to refuse the old report")
            assert request.exists(), "rejected report consumed the fall request"
            marked = pose.pack_report(3, 3, Pose())
            assert marked[2:] == bytes((sw.LYING, 1)) and os.write(7, marked) == len(marked)
            assert not request.exists(), "accepted report did not clear the fall request"
            assert pose.pack_report(4, 4, Pose())[2:] == bytes((sw.STANDING, 0))
    print("PASS T8 keeps the fall request until a marked report is accepted")


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("t8-site.py"))
