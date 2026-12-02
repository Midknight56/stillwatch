#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson

import argparse
from fractions import Fraction
from http.client import parse_headers
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from itertools import cycle
import math
from pathlib import Path
import re
import shutil
import subprocess
from threading import Event
import time

from PIL import Image, ImageDraw


DEFAULT_FPS = 15
SYNTHETIC_FRAMES = 450
BOUNDARY = "stillwatch-frame"


def encode_jpeg(image):
    with BytesIO() as buffer:
        image.save(buffer, format="JPEG", quality=85)
        return buffer.getvalue()


def load_frames(folder):
    if not folder.is_dir():
        raise ValueError(f"frame folder does not exist: {folder}")
    paths = sorted(
        (path for path in folder.iterdir()
         if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png"}
         and re.fullmatch(r"[0-9]+", path.stem)),
        key=lambda path: (int(path.stem), path.name),
    )
    if not paths:
        raise ValueError(f"no numbered JPEG or PNG frames in: {folder}")
    frames = []
    for path in paths:
        if path.suffix.lower() == ".png":
            with Image.open(path) as image:
                frames.append(encode_jpeg(image.convert("RGB")))
        else:
            frames.append(path.read_bytes())
    return frames


def synthetic_frames(size):
    width, height = size
    diameter = max(1, min(width, height) // 6)
    for number in range(SYNTHETIC_FRAMES):
        image = Image.new("RGB", size, "#223850")
        draw = ImageDraw.Draw(image)
        x = (number * 7) % (width - diameter + 1)
        y = (number * 5) % (height - diameter + 1)
        draw.ellipse((x, y, x + diameter - 1, y + diameter - 1), fill="#f4b92c")
        draw.rectangle((4, 4, 88, 24), fill="black")
        draw.text((8, 7), f"Frame {number:03d}", fill="white")
        yield encode_jpeg(image)


def clip_rate(path):
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=avg_frame_rate", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=10,
        )
        try:
            rate = float(Fraction(result.stdout.strip()))
        except (ValueError, ZeroDivisionError):
            return DEFAULT_FPS
        if result.returncode == 0 and rate > 0:
            return rate
    return DEFAULT_FPS


def video_frames(ffmpeg, path, size, once):
    command = [ffmpeg, "-nostdin", "-v", "error"]
    if not once:
        command += ["-stream_loop", "-1"]
    width, height = size
    command += [
        "-i", str(path), "-map", "0:v:0", "-an", "-sn", "-dn",
        "-vf", f"scale={width}:{height}", "-fps_mode", "passthrough",
        "-c:v", "mjpeg", "-threads", "1", "-f", "mpjpeg", "pipe:1",
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as decoder:
        try:
            stream = decoder.stdout
            while stream.readline() == b"--ffmpeg\r\n":
                headers = parse_headers(stream)
                if not headers:
                    break
                length = int(headers["Content-Length"])
                jpeg = stream.read(length)
                if len(jpeg) != length or stream.read(2) != b"\r\n":
                    raise ValueError("incomplete JPEG from video decoder")
                yield jpeg
            if decoder.wait(timeout=5) != 0:
                raise ValueError("could not decode video")
        finally:
            if decoder.poll() is None:
                decoder.kill()


class CameraServer(ThreadingHTTPServer):
    daemon_threads = False
    allow_reuse_address = True

    def __init__(self, address, frames, fps):
        super().__init__(address, CameraHandler)
        self.frames = frames
        self.fps = fps
        self.stopping = Event()


class CameraHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def log_request(self, code="-", size="-"):
        pass

    def do_GET(self):
        try:
            if self.path == "/health":
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", "3")
                self.end_headers()
                self.wfile.write(b"ok\n")
            elif self.path == "/stream.mjpg":
                self.send_stream()
            else:
                self.send_error(404)
        except (ConnectionError, TimeoutError):
            return

    def send_stream(self):
        self.send_response(200)
        self.send_header("Content-Type", f"multipart/x-mixed-replace; boundary={BOUNDARY}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        frames = self.server.frames()
        try:
            start = None
            for sequence, jpeg in enumerate(frames):
                now = time.monotonic()
                if start is None:
                    start = now
                delay = start + sequence / self.server.fps - now
                if self.server.stopping.wait(max(0, delay)):
                    break
                header = (f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\n"
                          f"Content-Length: {len(jpeg)}\r\nX-Frame-Seq: {sequence}\r\n\r\n")
                self.wfile.write(header.encode("ascii") + jpeg + b"\r\n")
            self.wfile.write(f"--{BOUNDARY}--\r\n".encode("ascii"))
        except (ValueError, subprocess.SubprocessError) as error:
            self.log_error("%s", error)
        finally:
            if hasattr(frames, "close"):
                frames.close()


def parse_size(value):
    match = re.fullmatch(r"([1-9][0-9]*)x([1-9][0-9]*)", value)
    if not match:
        raise argparse.ArgumentTypeError("size must be WIDTHxHEIGHT with positive integers")
    return tuple(map(int, match.groups()))


def main():
    parser = argparse.ArgumentParser(description="Serve a clip as an MJPEG camera.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--frames", type=Path, help="folder of numbered JPEG or PNG frames")
    source.add_argument("--video", type=Path, help="video to decode with ffmpeg")
    source.add_argument("--synthetic", action="store_true", help="draw numbered test frames")
    playback = parser.add_mutually_exclusive_group()
    playback.add_argument("--loop", dest="once", action="store_false", help="repeat (default)")
    playback.add_argument("--once", dest="once", action="store_true", help="play once per viewer")
    parser.set_defaults(once=False)
    parser.add_argument("--fps", type=float, help="frames per second (clip rate or 15 by default)")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--size", type=parse_size, default="640x480",
                        help="synthetic or video frame size (default 640x480)")
    args = parser.parse_args()
    if args.fps is not None and (not math.isfinite(args.fps) or args.fps <= 0):
        parser.error("fps must be positive and finite")
    if not 0 <= args.port <= 65535:
        parser.error("port must be in the range 0 through 65535")

    try:
        fps = args.fps or DEFAULT_FPS
        if args.video is not None:
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                raise ValueError("ffmpeg was not found on PATH")
            path = args.video.resolve()
            if not path.is_file():
                raise ValueError(f"video file does not exist: {path}")
            fps = args.fps or clip_rate(path)

            def frames():
                return video_frames(ffmpeg, path, args.size, args.once)
        else:
            clip = load_frames(args.frames) if args.frames else list(synthetic_frames(args.size))

            def frames():
                return iter(clip) if args.once else cycle(clip)

        with CameraServer((args.bind, args.port), frames, fps) as server:
            try:
                print(f"port={server.server_port}", flush=True)
                server.serve_forever()
            finally:
                server.stopping.set()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
