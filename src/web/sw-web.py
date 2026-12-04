#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Serve the Stillwatch family view and local home setup."""

import argparse
from datetime import date
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
from struct import error as RecordError
import threading
from urllib.parse import urlsplit

from web_setup import read_room, read_setup, store_setup
from web_state import Observer


ASSETS = {
    "family": {"/": ("family.html", "text/html"), "/family.js": ("family.js", "text/javascript")},
    "setup": {"/": ("setup.html", "text/html"), "/setup.js": ("setup.js", "text/javascript")},
}
SHARED_ASSETS = {"/style.css": ("style.css", "text/css")}
MAX_BODY = 32 * 1024
LOCAL_HOST = re.compile(r"(127\.0\.0\.1|localhost)(?::[0-9]{1,5})?", re.IGNORECASE)
INCIDENT = re.compile(r"[1-9][0-9]{0,19}")
MAX_PICTURE = 512 * 1024
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; "
       "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")


class Service:
    def __init__(self, data_dir, room, family_origin, guard_log, *, observer=None, picture=None):
        self.picture = picture
        self.observer = observer if observer is not None else Observer(data_dir, guard_log)
        self.room = room
        self.family_origin = family_origin
        self.setup_lock = threading.Lock()
        directory = Path(__file__).resolve().parent
        self.assets = {
            role: {route: ((directory / name).read_bytes(), mime)
                   for route, (name, mime) in (assets | SHARED_ASSETS).items()}
            for role, assets in ASSETS.items()
        }


class ViewHandler(BaseHTTPRequestHandler):
    def __init__(self, role, service, *args):
        self.role, self.service = role, service
        super().__init__(*args)

    def setup(self):
        self.request.settimeout(4)
        super().setup()

    def log_message(self, *args):
        pass

    def reply(self, status, body, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime if mime.startswith("image/") else mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass

    def json(self, status, value):
        self.reply(status, json.dumps(value, separators=(",", ":")).encode(), "application/json")

    def error(self, status, message):
        self.json(status, {"error": message})

    def origin(self):
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1:
            return None
        host = hosts[0].lower()
        configured = self.service.family_origin if self.role == "family" else None
        if configured:
            return configured if urlsplit(configured).netloc == host else None
        return f"http://{host}" if LOCAL_HOST.fullmatch(host) else None

    def do_GET(self):
        if not self.origin():
            self.error(403, "Use the Stillwatch address")
            return
        path, _, query = self.path.partition("?")
        asset = self.service.assets[self.role].get(path)
        if asset:
            self.reply(200, *asset)
        elif self.role == "family" and path == "/api/state":
            day = None
            if query:
                try:
                    if not re.fullmatch(r"day=[0-9]{4}-[0-9]{2}-[0-9]{2}", query):
                        raise ValueError
                    day = date.fromisoformat(query[4:]).isoformat()
                except ValueError:
                    self.error(400, "Choose a valid day")
                    return
            self.json(200, self.service.observer.view(day))
        elif self.role == "family" and path == "/api/camera.jpg":
            # The newest frame vision read, with the body points it found, written by vision.
            try:
                with open(self.service.picture, "rb") as source:
                    picture = source.read(MAX_PICTURE + 1)
            except (OSError, TypeError):
                picture = b""
            if not picture.startswith(b"\xff\xd8") or len(picture) > MAX_PICTURE:
                self.error(404, "No camera picture yet")
                return
            self.reply(200, picture, "image/jpeg")
        elif self.role == "setup" and path == "/api/setup":
            try:
                with self.service.setup_lock:
                    setup = read_setup(read_room(self.service.room))
            except (OSError, ValueError):
                self.error(503, "Could not read home setup")
                return
            self.json(200, setup)
        else:
            self.error(404, "Page unavailable")

    def do_POST(self):
        route = "/api/answer" if self.role == "family" else "/api/setup"
        if self.path != route:
            self.error(404, "Page unavailable")
            return
        origin = self.origin()
        if not origin or self.headers.get_all("Origin", []) != [origin]:
            self.error(403, "Open the Stillwatch page before sending changes")
            return
        lengths = self.headers.get_all("Content-Length", [])
        if (self.headers.get("Transfer-Encoding") is not None or
                self.headers.get_content_type() != "application/json" or
                len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,5}", lengths[0]) or
                not 0 < int(lengths[0]) <= MAX_BODY):
            self.error(400, "Send a small setup or answer record")
            return
        try:
            data = json.loads(self.rfile.read(int(lengths[0])))
        except (UnicodeError, ValueError, RecursionError, TimeoutError):
            self.error(400, "Invalid record")
            return
        try:
            if self.role == "family":
                self.answer(data)
            else:
                with self.service.setup_lock:
                    store_setup(self.service.room, data)
                self.json(200, {"saved": True})
        except ValueError as error:
            self.error(400, str(error))
        except (OSError, RecordError):
            self.error(503, "Stillwatch could not apply the change")

    def answer(self, data):
        if (not isinstance(data, dict) or data.keys() != {"incident", "reply"}
                or data["reply"] != "FINE" or not isinstance(data["incident"], str)
                or not INCIDENT.fullmatch(data["incident"])
                or int(data["incident"]) >= 2**64):
            raise ValueError("Send OK with the displayed incident")
        if not self.service.observer.fine(int(data["incident"])):
            self.error(409, "The check has changed. Review the current status.")
            return
        self.json(200, {"saved": True})


def serve(service, family_port, setup_port, ready=None):
    with ThreadingHTTPServer(("127.0.0.1", family_port), partial(ViewHandler, "family", service)) as family:
        with ThreadingHTTPServer(("127.0.0.1", setup_port), partial(ViewHandler, "setup", service)) as setup:
            stop = threading.Event()
            observer = threading.Thread(target=service.observer.run, args=(stop,))
            local_setup = threading.Thread(target=setup.serve_forever, daemon=True)
            observer.start()
            local_setup.start()
            try:
                if ready:
                    ready(family.server_port)
                family.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                stop.set()
                setup.shutdown()
                local_setup.join()
                observer.join()


def main():
    directory = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=directory, help="Guard log and web history directory")
    parser.add_argument("--guard-log", type=Path, help="Read guard events from this path")
    parser.add_argument("--room", type=Path, help="Existing private room file. Defaults to room.json in the data directory.")
    parser.add_argument("--port", type=int, default=8080, help="Family loopback port")
    parser.add_argument("--setup-port", type=int, default=8081, help="Setup loopback port")
    parser.add_argument("--family-origin", help="Exact HTTPS origin for a private family proxy")
    parser.add_argument("--picture", type=Path, default=Path("/tmp/stillwatch/run/picture/camera.jpg"),
                        help="Camera picture file written by vision")
    args = parser.parse_args()
    if args.family_origin:
        url = urlsplit(args.family_origin)
        if (url.scheme != "https" or not url.hostname or url.username is not None or
                args.family_origin != f"https://{url.netloc.lower()}"):
            parser.error("The family origin must be one HTTPS origin")

    os.umask(0o077)
    service = Service(args.data_dir, args.room or args.data_dir / "room.json", args.family_origin,
                      args.guard_log, picture=args.picture)
    serve(service, args.port, args.setup_port)


if __name__ == "__main__":
    main()
