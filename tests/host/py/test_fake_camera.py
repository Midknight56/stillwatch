# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http import HTTPStatus
from http.client import parse_headers
from io import BytesIO
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess
import sys
import tempfile
from threading import Barrier
import time
import unittest
from urllib.request import ProxyHandler, build_opener


def open_url(url):
    return build_opener(ProxyHandler({})).open(url, timeout=5)


def read_frames(url, limit=None):
    with open_url(url) as response:
        if response.headers.get_content_type() != "multipart/x-mixed-replace":
            raise ValueError("expected a multipart camera stream")
        boundary = response.headers.get_param("boundary")
        if not boundary:
            raise ValueError("missing multipart boundary")
        marker = b"--" + boundary.encode("ascii")
        count = 0
        while True:
            line = response.readline()
            if line == marker + b"--\r\n":
                if response.read(1) != b"":
                    raise ValueError("extra data after the closing boundary")
                return
            if line != marker + b"\r\n":
                raise ValueError("invalid frame boundary")
            headers = parse_headers(response)
            if headers["Content-Type"] != "image/jpeg":
                raise ValueError("invalid frame type")
            size = int(headers["Content-Length"])
            payload = response.read(size)
            if (len(payload) != size or not payload.startswith(b"\xff\xd8")
                    or not payload.endswith(b"\xff\xd9") or response.read(2) != b"\r\n"):
                raise ValueError("invalid frame payload or separator")
            yield int(headers["X-Frame-Seq"]), payload, time.monotonic()
            count += 1
            if count == limit:
                return


class FakeCameraTest(unittest.TestCase):
    def setUp(self):
        self.script = Path(__file__).resolve().parents[3] / "scripts" / "fake-camera.py"

    @contextmanager
    def camera(self, *args):
        command = [sys.executable, str(self.script), "--bind", "127.0.0.1", "--port", "0"]
        with subprocess.Popen(command + list(args), stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True) as server:
            try:
                readable, _, _ = select.select([server.stdout], [], [], 10)
                self.assertTrue(readable, "camera did not report its port")
                ready = server.stdout.readline().strip()
                self.assertRegex(ready, r"^port=\d+$")
                yield "http://127.0.0.1:" + ready.split("=")[1]
            finally:
                if server.poll() is None:
                    server.send_signal(signal.SIGINT)
                try:
                    output, _ = server.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.communicate()
                    raise
            self.assertEqual(server.returncode, 0, output)

    @contextmanager
    def folder(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            Image.new("RGB", (24, 18), "red").save(folder / "10.jpg")
            Image.new("RGBA", (24, 18), "blue").save(folder / "2.png")
            Image.new("RGB", (24, 18), "green").save(folder / "1.jpeg")
            yield folder

    def test_parts_and_once_end_in_number_order(self):
        from PIL import Image

        with self.folder() as folder, self.camera("--frames", str(folder), "--once") as base:
            with open_url(base + "/health") as response:
                self.assertEqual(response.status, HTTPStatus.OK)
                self.assertEqual(response.read().strip(), b"ok")
            frames = list(read_frames(base + "/stream.mjpg"))
            self.assertEqual([seq for seq, _, _ in frames], [0, 1, 2])
            self.assertEqual(frames[0][1], (folder / "1.jpeg").read_bytes())
            self.assertEqual(frames[2][1], (folder / "10.jpg").read_bytes())
            with Image.open(BytesIO(frames[1][1])) as image:
                self.assertEqual(image.format, "JPEG")
                self.assertEqual(image.size, (24, 18))
                red, green, blue = image.getpixel((0, 0))
                self.assertLess(red + green, 10)
                self.assertGreater(blue, 245)

    def test_default_rate_and_sequence_over_ten_seconds(self):
        with self.camera("--synthetic", "--loop", "--size", "160x120") as base:
            frames = list(read_frames(base + "/stream.mjpg", limit=151))
        self.assertEqual([seq for seq, _, _ in frames], list(range(151)))
        rate = 150 / (frames[-1][2] - frames[0][2])
        self.assertLessEqual(abs(rate - 15), 15 * 0.02)
        self.assertNotEqual(frames[0][1], frames[1][1])

    def test_two_viewers_each_receive_every_frame(self):
        with self.folder() as folder, self.camera("--frames", str(folder), "--once",
                                                  "--fps", "3") as base:
            barrier = Barrier(2, timeout=3)

            def read_viewer():
                frames = read_frames(base + "/stream.mjpg")
                first = next(frames)
                barrier.wait()
                return [(seq, payload) for seq, payload, _ in [first, *frames]]

            with ThreadPoolExecutor(max_workers=2) as viewers:
                first = viewers.submit(read_viewer)
                second = viewers.submit(read_viewer)
                received = first.result()
                self.assertEqual(received, second.result())
        self.assertEqual([seq for seq, _ in received], [0, 1, 2])

    def test_loop_keeps_sequence_across_clip_boundary(self):
        with self.folder() as folder, self.camera("--frames", str(folder), "--fps", "60") as base:
            frames = list(read_frames(base + "/stream.mjpg", limit=7))
        self.assertEqual([seq for seq, _, _ in frames], list(range(7)))
        self.assertEqual([payload for _, payload, _ in frames[3:6]],
                         [payload for _, payload, _ in frames[:3]])

    def test_missing_folder_has_clear_error(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "missing"
            run = subprocess.run([sys.executable, str(self.script), "--frames", str(missing)],
                                 capture_output=True, text=True, timeout=5)
        self.assertEqual(run.returncode, 2)
        self.assertIn(f"frame folder does not exist: {missing}", run.stderr)

    def test_missing_ffmpeg_has_clear_error(self):
        with tempfile.TemporaryDirectory() as folder:
            clip = Path(folder) / "clip.mkv"
            clip.touch()
            run = subprocess.run([sys.executable, str(self.script), "--video", str(clip)],
                                 env={**os.environ, "PATH": folder},
                                 capture_output=True, text=True, timeout=5)
        self.assertEqual(run.returncode, 2)
        self.assertIn("ffmpeg was not found on PATH", run.stderr)

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is optional")
    def test_video_reads_clip_at_its_rate(self):
        with tempfile.TemporaryDirectory() as folder:
            clip = str(Path(folder) / "clip.mkv")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=32x24:rate=5", "-frames:v", "4",
                            "-c:v", "ffv1", clip], check=True, timeout=10)
            with self.camera("--video", clip, "--once", "--size", "32x24") as base:
                frames = list(read_frames(base + "/stream.mjpg"))
        self.assertEqual([seq for seq, _, _ in frames], list(range(4)))
        self.assertAlmostEqual(frames[-1][2] - frames[0][2], 0.6, delta=0.15)


if __name__ == "__main__":
    url, expected = sys.argv[1], int(sys.argv[2])
    count = 0
    for seq, _, _ in read_frames(url):
        if seq != count:
            raise SystemExit(f"expected sequence {count}, got {seq}")
        count += 1
    if count != expected:
        raise SystemExit(f"expected {expected} frames, got {count}")
    print(f"PASS: {count}/{expected} JPEG frames in order, sequence 0 through {count - 1}")
