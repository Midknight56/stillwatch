# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Stillwatch 0.1 local records. Field order and units are in include/sw_msgs.h."""
import errno
import os
from struct import Struct
import time

VERSION = 1
FRAME, REPORT, STATE, ALERT, ANSWER = range(1, 6)
UNKNOWN, STANDING, SITTING, LYING = range(4)
NO_OBJECT, CUP, PHONE, BOOK = range(4)
NORMAL, UNCERTAIN, CHECKING, ALERT_FAMILY, ALERT_CONTACT = range(5)
NO_ALERT, FAMILY, CONTACT = range(3)
NONE, FINE, HELP, ACK = range(4)
DEVICE = "/dev/stillwatch"
ALERT_DEVICE = "/dev/stillwatch-alert"
FRAME_FIFO = "/tmp/stillwatch/frame-ready"
# The newest camera picture with its body points, for the family page.
# Vision owns the folder and writes the picture; each picture then belongs to the web user, who alone reads it.
CAMERA_PICTURE = "/tmp/stillwatch/run/picture/camera.jpg"
PICTURE_OWNER = (7103, 7102)
FRAME_SHM = "/sw-frame"
FRAME_LOCK = "/sw-frame-lock"
FRAME_CAPACITY = 2 * 1024 * 1024
POINT_COUNT = 33
MISSING_POINT = 65535

_PREFIX = "<HBBIQ"  # size, kind, minor version, count, monotonic milliseconds
HEADER = Struct(_PREFIX)
FRAME_RECORD = Struct(_PREFIX + "IHH")
REPORT_RECORD = Struct(_PREFIX + "4B66H")
STATE_RECORD = Struct(_PREFIX + "QQB7x152s")
ALERT_RECORD = Struct(_PREFIX + "QB7x")
ANSWER_RECORD = Struct(_PREFIX + "QB7x")


def open_device(path, flags, timeout=2):
    end = time.monotonic() + timeout
    while True:
        try:
            return os.open(path, flags)
        except OSError as error:
            if error.errno not in (errno.ENOENT, errno.ENODEV, errno.ENXIO):
                raise
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise
            time.sleep(min(0.05, remaining))
