# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Observe the live family page without a tap or a film capture."""

import subprocess
import sys

from playwright.sync_api import expect, sync_playwright

from session import PHONE, free_port, open_page


def run(machine, ssh_port, browser_path):
    port = free_port()
    with subprocess.Popen(
        ["sshpass", "-p", "qnxuser", "ssh", "-NT", "-o", "StrictHostKeyChecking=no",
         "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
         "-o", "ExitOnForwardFailure=yes", "-L", f"127.0.0.1:{port}:127.0.0.1:8080",
         "-p", ssh_port, "qnxuser@127.0.0.1"],
        stdin=subprocess.DEVNULL,
    ) as tunnel:
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=browser_path, headless=True,
                                                     args=["--mute-audio", "--disable-background-networking"])
                page = browser.new_page(viewport=PHONE, is_mobile=True, has_touch=True)
                answers = []
                page.on("request", lambda request: answers.append(request.url)
                        if request.method == "POST" and request.url.endswith("/api/answer") else None)
                open_page(page, f"http://127.0.0.1:{port}")
                phase = page.locator("#phase")
                incident = page.locator("#incident")
                feedback = page.locator("#answer-result")
                subprocess.run(["tools/qvm", "sudo", machine, "touch /tmp/stillwatch-film/begin-proof"],
                               check=True, timeout=10)
                for run in range(1, 11):
                    expect(incident).to_have_text(f"Incident {run}", timeout=5000)
                    expect(phase).to_have_text("Checking", timeout=2000)
                    expect(phase).to_have_text("Normal", timeout=16000)
                    expect(incident).to_be_hidden()
                    expect(feedback).to_have_text("")
                assert not answers, answers
                print("PASS The live family page showed Checking and Normal for all 10 runs with zero answer posts.")
                browser.close()
        finally:
            if tunnel.poll() is None:
                tunnel.terminate()
                tunnel.wait(timeout=5)


if __name__ == "__main__":
    run(*sys.argv[1:])
