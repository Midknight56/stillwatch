# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Run the fall fixture with the portable guard and local family page."""

import csv
import ctypes
import os
from pathlib import Path
import runpy
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src/web"
sys.path[:0] = [str(WEB), str(ROOT / "src/common"), str(ROOT / "film")]

import fixture
from web_state import Observer, now_ms
import sw_msgs as wire


class DemoGuard:
    def __init__(self, path, picture):
        self.picture = picture
        self.lib = ctypes.CDLL(str(path.resolve()))
        signatures = {
            "demo_init": [ctypes.c_uint64],
            "demo_tick": [ctypes.c_uint64],
            "demo_report": [ctypes.c_char_p, ctypes.c_uint64],
            "demo_fine": [ctypes.c_uint64, ctypes.c_uint64],
            "demo_state": [ctypes.c_void_p],
            "demo_alert": [ctypes.c_void_p],
        }
        for name, types in signatures.items():
            function = getattr(self.lib, name)
            function.argtypes = types
            function.restype = None
        with (ROOT / "film/film-reports.csv").open(newline="") as source:
            self.standing, self.lying, *_ = csv.DictReader(source)
        # Real lying results from the frames after the fall, sent as live vision would.
        with (ROOT / "film/film-filler.csv").open(newline="") as source:
            self.after_fall = list(csv.DictReader(source))
        self.last_report = 0
        self.start = now_ms()
        self.last_standing = self.start - 1000
        self.sequence = 0
        self.fell = False
        self.lib.demo_init(self.start)

    def read(self, path, shape, kind):
        now = now_ms()
        row = None
        if now < self.start + 4000:
            if now >= self.last_standing + 500:
                row = self.standing
                self.last_standing = now
        elif not self.fell:
            row = self.lying
            self.fell = True
            self.last_report = now
        elif now >= self.last_report + 500:
            row = self.after_fall[self.sequence % len(self.after_fall)]
            self.last_report = now
        if row:
            self.sequence += 1
            fixture.show_picture(row, self.picture)
            self.lib.demo_report(fixture.report(row, self.sequence, now), now)
        self.lib.demo_tick(now)
        payload = ctypes.create_string_buffer(shape.size)
        snapshot = self.lib.demo_state if kind == wire.STATE else self.lib.demo_alert
        snapshot(payload)
        return shape.unpack(payload.raw)

    def fine(self, incident):
        self.lib.demo_fine(incident, now_ms())


def main():
    web = runpy.run_path(str(WEB / "sw-web.py"))
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="stillwatch-demo-") as temp:
        directory = Path(temp)
        guard = DemoGuard(Path(sys.argv[1]), directory / "camera.jpg")
        observer = Observer(directory, read=guard.read, answer=guard.fine)
        service = web["Service"](directory, directory / "room.json", None, None, observer=observer,
                                  picture=directory / "camera.jpg")
        web["serve"](service, 0, 0, ready=lambda port: print(f"Family page: http://127.0.0.1:{port}/", flush=True))


if __name__ == "__main__":
    main()
