# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Capture one guest shell and an unchanged phone viewport on one clock."""

import codecs
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import select
import socket
import subprocess
import sys
import threading
import time

from playwright.sync_api import Error, sync_playwright


PROMPT = "QNX# "
PHONE = {"width": 430, "height": 590}
END = 56
POLL = 0.25


class Session:
    def __init__(self, process, raw):
        self.process = process
        self.raw = raw
        self.decode = codecs.getincrementaldecoder("utf-8")()
        self.events = []
        self.start = None
        self.started = threading.Event()

    def at_prompt(self, limit):
        deadline = time.monotonic() + limit
        output = ""
        while (remaining := deadline - time.monotonic()) > 0:
            ready, _, _ = select.select([self.process.stdout], [], [], remaining)
            if not ready:
                break
            data = os.read(self.process.stdout.fileno(), 4096)
            if not data:
                break
            self.raw.write(data)
            chunk = self.decode.decode(data)
            if self.start is not None and chunk:
                self.events.append([self.elapsed(), chunk])
            output += chunk
            if output.endswith(PROMPT):
                return output
            if len(output) > 65_536:
                raise ValueError("The guest shell produced too much output")
        raise ValueError("The guest shell did not return to its prompt")

    def send(self, command):
        self.process.stdin.write((command + "\n").encode())
        self.process.stdin.flush()

    def elapsed(self):
        return time.monotonic() - self.start

    def capture(self, initial):
        self.start = time.monotonic()
        self.events.append([0, initial])
        self.started.set()
        self.send("uname -a")
        self.at_prompt(5)
        self.send("sh /tmp/stillwatch-film/demo.sh")
        self.at_prompt(65)
        self.send("exit")
        if self.process.wait(timeout=5):
            raise ValueError("The guest demo did not finish. See terminal.raw.")
        return self.events


def open_page(page, url):
    for _ in range(15):
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=1500)
        except Error:
            time.sleep(0.2)
            continue
        if response.ok:
            return
        break
    raise ValueError("The live family page did not open")


def page_state(page):
    return page.evaluate("""() => {
        const text = id => document.getElementById(id);
        const incident = text("incident");
        return [
            text("phase").textContent,
            incident.hidden ? "" : incident.textContent.replace(/^Incident /, ""),
            text("answer-result").textContent,
        ];
    }""")


def tap_ok(page, family, incident):
    with page.expect_response(lambda response: response.url == family + "/api/answer"
                              and response.request.method == "POST", timeout=2000) as reply:
        page.get_by_role("button", name="I'm OK").tap(timeout=1500)
    response = reply.value
    if not response.ok or response.request.post_data_json != {"incident": incident, "reply": "FINE"}:
        raise ValueError("The phone did not send OK for the displayed check")


def save_phone(output, frames, at, state, pixels):
    name = f"phone/{len(frames):04}.png"
    (output / name).write_bytes(pixels)
    frames.append([at, name, *state])


def record_phone(page, family, session, terminal, output, frames):
    if not session.started.wait(timeout=3):
        raise ValueError("The terminal clock did not start")
    tapped = False
    while True:
        started = session.elapsed()
        if terminal.done():
            terminal.result()
        status = page_state(page)
        pixels = page.screenshot(timeout=1800)
        at = session.elapsed()
        if status == page_state(page):
            save_phone(output, frames, at, status, pixels)
            if not tapped and 21 <= at < 23 and status[:2] == ["Checking", "2"]:
                tap_ok(page, family, "2")
                tapped = True
        if at >= END:
            break
        time.sleep(max(0, started + POLL - session.elapsed()))
    if not tapped:
        raise ValueError("The phone OK was outside its scene")
    (output / "phone.json").write_text(json.dumps(frames) + "\n", encoding="utf-8")


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def record(port, output, executable):
    local = free_port()
    family = f"http://127.0.0.1:{local}"
    command = [
        "sshpass", "-p", "qnxuser", "ssh", "-tt", "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=8",
        "-o", "ExitOnForwardFailure=yes", "-L", f"127.0.0.1:{local}:127.0.0.1:8080",
        "-p", port, "qnxuser@127.0.0.1", "env ENV=/dev/null TERM=dumb PS1='QNX# ' sh -i",
    ]
    with (output / "terminal.raw").open("wb") as raw, (output / "connection.log").open("wb") as log:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as remote:
            try:
                session = Session(remote, raw)
                initial = session.at_prompt(20)
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(executable_path=executable, headless=True,
                                                         args=["--mute-audio", "--disable-background-networking"])
                    try:
                        page = browser.new_page(viewport=PHONE, is_mobile=True, has_touch=True)
                        open_page(page, family)
                        if not page.evaluate("document.documentElement.scrollWidth === innerWidth"):
                            raise ValueError("The family page does not fit the phone")
                        frames = []
                        (output / "phone").mkdir()
                        save_phone(output, frames, 0, page_state(page), page.screenshot(timeout=1800))
                        with ThreadPoolExecutor(max_workers=1) as pool:
                            terminal = pool.submit(session.capture, initial)
                            try:
                                record_phone(page, family, session, terminal, output, frames)
                                events = terminal.result(timeout=12)
                            except BaseException:
                                if remote.poll() is None:
                                    remote.terminate()
                                raise
                    finally:
                        browser.close()
            finally:
                if remote.poll() is None:
                    remote.kill()
                    remote.wait()
    (output / "terminal.json").write_text(json.dumps(events) + "\n", encoding="utf-8")


if __name__ == "__main__":
    try:
        record(sys.argv[1], Path(sys.argv[2]), sys.argv[3])
    except (Error, OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
