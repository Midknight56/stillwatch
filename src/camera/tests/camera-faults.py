#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson

from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
import time

from PIL import Image


LIMIT = 2 * 1024 * 1024


def exact_size_jpeg():
    with BytesIO() as buffer:
        Image.new("RGB", (17, 19)).save(buffer, format="JPEG")
        jpeg = buffer.getvalue()
    padding = LIMIT - len(jpeg)
    markers = []
    while padding:
        size = min(padding, 65537)
        if 0 < padding - size < 4:
            size -= 4
        markers.append(b"\xff\xef" + (size - 2).to_bytes(2, "big") + bytes(size - 4))
        padding -= size
    return jpeg[:2] + b"".join(markers) + jpeg[2:]


class Faults(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def part(self, size, data=b"", mime="image/jpeg"):
        self.wfile.write(
            f"--bounds\r\nContent-Type: {mime}\r\nContent-Length: {size}\r\n\r\n".encode()
            + data + b"\r\n"
        )

    def do_GET(self):
        self.send_response(200)
        if self.path == "/health":
            self.end_headers()
            self.wfile.write(b"ok\n")
            return
        self.send_header("Content-Type", 'multipart/x-mixed-replace; boundary="bounds"')
        self.end_headers()
        try:
            self.server.attempt += 1
            if self.server.attempt == 1:
                self.part(0)
                self.part(3, b"bad")
                self.part(4, b"\xff\xd8\xff\xd9")
                self.part(LIMIT, self.server.jpeg, "application/octet-stream")
                self.part(LIMIT + 1)
            else:
                time.sleep(0.5)
                self.part(LIMIT, self.server.jpeg)
                time.sleep(1)
        except ConnectionError:
            pass


with HTTPServer(("127.0.0.1", 8081), Faults) as server:
    server.attempt = 0
    server.jpeg = exact_size_jpeg()
    print("port=8081", flush=True)
    server.serve_forever()
