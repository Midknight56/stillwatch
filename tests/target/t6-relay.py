# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Local test receipt service. No external requests or real recipients."""
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from threading import Lock


KEY = bytes(32)
ALERT = re.compile(r"sw-([1-9][0-9]*)-1")


class Relay(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, record):
        payload = json.dumps(record).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        if self.path != "/v1/alert" or not 0 < length < 128:
            self.send(400, {})
            return
        body = self.rfile.read(length)
        text = f"POST\n{self.path}\nt6\n{self.headers.get('X-Time')}\n".encode() + body
        mac = hmac.new(KEY, text, hashlib.sha256).hexdigest()
        record = json.loads(body)
        if (self.headers.get("X-Home") != "t6" or
                not hmac.compare_digest(mac, self.headers.get("X-Signature", "")) or
                set(record) != {"id"} or not ALERT.fullmatch(record["id"])):
            self.send(403, {})
            return
        with self.server.lock:
            count = self.server.alerts.get(record["id"], 0) + 1
            self.server.alerts[record["id"]] = count
        self.send(201 if count == 1 else 200, {})

    def do_GET(self):
        if self.path == "/t6/alerts":
            with self.server.lock:
                alerts = self.server.alerts.copy()
            self.send(200, alerts)
        elif self.path.startswith("/v1/status/"):
            self.send(200, {"id": self.path.rsplit("/", 1)[-1]})
        else:
            self.send(404, {})


with ThreadingHTTPServer(("127.0.0.1", 0), Relay) as server:
    server.alerts = {}
    server.lock = Lock()
    print(f"port={server.server_port}", flush=True)
    server.serve_forever()
