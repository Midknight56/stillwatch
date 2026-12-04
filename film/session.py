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

from layout import PHONE_SIZE, SETUP_SIZE

PROMPT = "QNX# "
PHONE = dict(zip(("width", "height"), PHONE_SIZE))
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
            text("posture").textContent,
            // The number of the camera picture on screen, or "" before the first one loads.
            text("picture").hidden ? "" : (text("picture").dataset.count || ""),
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


def record_phone(page, family, setup, session, terminal, output, frames):
    if not session.started.wait(timeout=3):
        raise ValueError("The terminal clock did not start")
    tapped = False
    spoken = (output / "spoken-reply.wav").is_file()
    setup_saved = False
    while True:
        started = session.elapsed()
        if terminal.done():
            terminal.result()
        status = page_state(page)
        pixels = page.screenshot(timeout=1800)
        at = session.elapsed()
        if status == page_state(page):
            save_phone(output, frames, at, status, pixels)
            if not spoken and not tapped and 21 <= at < 23 and status[:2] == ["Checking", "2"]:
                tap_ok(page, family, "2")
                tapped = True
        if at >= END:
            break
        if at >= 50 and not setup_saved:
            record_setup(page.context.browser, setup, output)
            setup_saved = True
        time.sleep(max(0, started + POLL - session.elapsed()))
    if not spoken and not tapped:
        raise ValueError("The phone OK was outside its scene")
    (output / "phone.json").write_text(json.dumps(frames) + "\n", encoding="utf-8")


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def record_setup(browser, url, output):
    page = browser.new_page(viewport=dict(zip(("width", "height"), SETUP_SIZE)), bypass_csp=True)
    try:
        open_page(page, url)
        page.locator('#setup-fields:not([disabled])').wait_for(timeout=3000)
        if (page.get_by_label("Family contact").input_value() != "Alex"
                or page.get_by_label("Emergency contact").input_value() != "Sam"
                or page.get_by_label("Quiet hours start").input_value() != "22:00"
                or page.get_by_label("Answer wait in seconds").input_value() != "7"
                or page.locator("#saved-zones polygon").count() != 1):
            raise ValueError("The local setup page did not show the recording home")
        page.add_style_tag(content="""
            :root { font-size: 14px; }
            .shell { width: 100%; padding: 12px 24px; }
            .masthead { margin: 0 0 12px; }
            #setup-fields { display: grid; grid-template-columns: 0.8fr 1fr; gap: 14px; }
            #setup-fields > .history { margin: 0; }
            .setup-panel { gap: 4px; }
            .setup-panel label { font-size: 15px; gap: 2px; }
            #room-diagram { width: 270px; }
            .settings-note { grid-column: 1 / -1; margin: 0; }
            input, select, button { min-height: 34px; }
        """)
        if not page.locator("#save").evaluate("node => node.getBoundingClientRect().bottom <= innerHeight"):
            raise ValueError("The complete local setup page does not fit the film")
        page.screenshot(path=output / "setup.png", timeout=2500)
    finally:
        page.close()


def record(port, output, executable):
    local = free_port()
    setup_port = free_port()
    while setup_port == local:
        setup_port = free_port()
    family = f"http://127.0.0.1:{local}"
    command = [
        "sshpass", "-p", "qnxuser", "ssh", "-tt", "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=8",
        "-o", "ExitOnForwardFailure=yes", "-L", f"127.0.0.1:{local}:127.0.0.1:8080",
        "-L", f"127.0.0.1:{setup_port}:127.0.0.1:8081",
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
                                record_phone(page, family, f"http://127.0.0.1:{setup_port}",
                                             session, terminal, output, frames)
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
