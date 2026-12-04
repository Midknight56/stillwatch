# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Check access to a populated private slot without reading out its pixels."""
import ctypes
import errno
import mmap
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time

import sw_msgs as wire


DENIED = {errno.EACCES, errno.EPERM}
ROOT = Path("/tmp/stillwatch")
MONITOR = "/dev/slm-stillwatch"
ROOM = ROOT / "run/web/room-local.json"
PICTURE = Path(wire.CAMERA_PICTURE)
# The smallest JPEG start and end marks: enough to prove the file moves, with no camera pixels.
TEST_PICTURE = b"\xff\xd8\xff\xd9"


def frame():
    lib = ctypes.CDLL(None, use_errno=True)
    lib.shm_open.argtypes = (ctypes.c_char_p, ctypes.c_int, ctypes.c_uint)
    fd = lib.shm_open(wire.FRAME_SHM.encode(), os.O_RDONLY, 0)
    if fd < 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))
    try:
        with mmap.mmap(fd, wire.FRAME_RECORD.size + wire.FRAME_CAPACITY,
                       flags=mmap.MAP_SHARED, prot=mmap.PROT_READ) as slot:
            note = wire.FRAME_RECORD.unpack_from(slot)
            start = wire.FRAME_RECORD.size
            if note[5] >= 4 and slot[start:start + 2] == b"\xff\xd8":
                return note
    finally:
        os.close(fd)


def result(action):
    try:
        action()
        return 0
    except OSError as error:
        return error.errno


def tcp():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM):
        pass


def open_room(flags):
    os.close(os.open(ROOM, flags))


def picture_write():
    # The real vision code that writes the family page picture.
    from camera_picture import store
    store(TEST_PICTURE, str(PICTURE), wire.PICTURE_OWNER)


def picture_read():
    with open(PICTURE, "rb") as picture:
        if picture.read(2) != b"\xff\xd8":
            raise OSError(errno.EIO, "not a camera picture")


def wait_for(read, message, seconds=12):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            value = read()
            if value:
                return value
        except (FileNotFoundError, ValueError, ConnectionError):
            pass
        time.sleep(0.04)
    raise AssertionError(message)


def monitor():
    wait_for(Path(MONITOR).exists, "Stillwatch monitor unavailable")
    return subprocess.check_output(["slmctl", "-n", MONITOR, "active -v"], text=True, timeout=5)


def role(mode, name, user, check):
    if mode == "typed":
        command = ["on", "-T", f"sw_{name}", "-u", user]
    elif name == "camera":
        command = ["on", "-u", user]
    else:
        launch = "send" if name == "notify" else name
        command = [str(ROOT / "sw-local"), "stock", launch]
    return int(subprocess.check_output(
        command + [shutil.which("python3"), "-B", str(ROOT / "t6-privacy.py"), check],
        text=True).strip())


def actual(name, check, expected):
    path = Path("/tmp", f"t6-{name}", check)
    pid, status = wait_for(lambda: tuple(map(int, path.read_text().split())),
                           f"{name} did not exercise {check}")
    assert status in expected, f"{name} {check} returned errno {status}"
    active = (line.split() for line in monitor().splitlines())
    assert any(row and row[0] == f"sw-{name}" and row[-1] == str(pid) for row in active), (
        f"{name} probe process is no longer supervised")


def check():
    mode = Path("/tmp/t6-mode").read_text().strip()
    if mode == "typed":
        policy = subprocess.check_output(["secpol", "-Q"], text=True)
        assert int(policy.split("policy id:", 1)[1].split()[0], 16) != 0
        print("PASS typed launch uses an active boot policy")
    wait_for(frame, "camera did not publish a synthetic frame")
    assert role(mode, "camera", "7101:7101", "frame") == 0
    assert role(mode, "camera", "7101:7101", "tcp") == 0
    print("PASS camera role reads its frame and opens a socket")

    if (ROOT / "sw-web").is_file():
        actual("web", "frame", DENIED)
        actual("web", "tcp", {0})
        print("PASS web process denied the camera slot and can open a socket")
    else:
        assert role(mode, "web", "7103:7102", "frame") in DENIED
        print("PASS web launch credentials deny the camera slot")
        print("SKIP web process absent")

    actual("vision", "tcp", DENIED)
    actual("vision", "frame", {0})
    print("PASS vision process reads the frame area and cannot open a socket")
    actual("vision", "picture-write", {0})
    if (ROOT / "sw-web").is_file():
        actual("web", "picture-read", {0})
        print("PASS vision process writes the family picture and the web process reads it")
    assert role(mode, "notify", "7102:7102", "picture-read") in DENIED
    assert role(mode, "camera", "7101:7101", "picture-read") in DENIED
    print("PASS notify and camera roles denied the family picture")
    actual("voice", "tcp", DENIED)
    actual("voice", "frame", DENIED)
    print("PASS voice process denied the camera slot and network")
    assert role(mode, "guard", "7102:7102", "frame") in DENIED
    assert role(mode, "guard", "7102:7102", "tcp") in DENIED
    print("PASS guard role denied the camera slot and network")
    assert role(mode, "notify", "7102:7102", "frame") in DENIED
    assert role(mode, "notify", "7102:7102", "tcp") == 0
    print("PASS notify role denied the camera slot and can open a socket")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        check()
    else:
        print(result({"frame": frame, "tcp": tcp, "picture-read": picture_read,
                      "room-read": lambda: open_room(os.O_RDONLY),
                      "room-write": lambda: open_room(os.O_WRONLY),
                      "room-list": lambda: os.listdir(ROOM.parent),
                      "room-create": lambda: os.close(os.open(ROOM.parent / "probe", os.O_CREAT | os.O_EXCL))
                      }[sys.argv[1]]))
