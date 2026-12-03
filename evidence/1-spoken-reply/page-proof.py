# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Save the answer wait on screen and observe each check without a tap."""

from pathlib import Path
import subprocess
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "film"))
from session import PHONE, free_port, open_page


def run(machine, ssh_port, browser_path):
    family_port, setup_port = free_port(), free_port()
    while setup_port == family_port:
        setup_port = free_port()
    with subprocess.Popen(
        ["sshpass", "-p", "qnxuser", "ssh", "-NT", "-o", "StrictHostKeyChecking=no",
         "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
         "-o", "ExitOnForwardFailure=yes",
         "-L", f"127.0.0.1:{family_port}:127.0.0.1:8080",
         "-L", f"127.0.0.1:{setup_port}:127.0.0.1:8081",
         "-p", ssh_port, "qnxuser@127.0.0.1"],
        stdin=subprocess.DEVNULL,
    ) as tunnel:
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=browser_path, headless=True,
                                                     args=["--mute-audio", "--disable-background-networking"])
                setup = browser.new_page()
                url = f"http://127.0.0.1:{setup_port}"
                open_page(setup, url)
                save = setup.get_by_role("button", name="Save setup")
                wait = setup.get_by_label("Answer wait in seconds")
                expect(save).to_be_enabled()
                wait.fill("10")
                save.click()
                expect(setup.locator("#setup-result")).to_have_text("Setup saved.")
                setup.reload(wait_until="domcontentloaded")
                expect(wait).to_have_value("10")
                expect(wait).to_be_visible()
                print("PASS Setup page saved and displayed an answer wait of 10 seconds after reload.", flush=True)
                setup.close()

                page = browser.new_page(viewport=PHONE, is_mobile=True, has_touch=True)
                answers = []
                page.on("request", lambda request: answers.append(request.url)
                        if request.method == "POST" and request.url.endswith("/api/answer") else None)
                open_page(page, f"http://127.0.0.1:{family_port}")
                phase = page.locator("#phase")
                incident = page.locator("#incident")
                feedback = page.locator("#answer-result")
                button = page.get_by_role("button", name="I'm OK")
                subprocess.run(["tools/qvm", "sudo", machine, "touch /tmp/stillwatch-film/begin-proof"],
                               check=True, timeout=10)
                for run in range(1, 11):
                    expect(incident).to_have_text(f"Incident {run}", timeout=5000)
                    expect(phase).to_have_text("Checking", timeout=2000)
                    expect(phase).to_have_text("Normal", timeout=12000)
                    expect(incident).to_be_hidden()
                    expect(button).to_be_hidden()
                    expect(feedback).to_have_text("")
                    print(f"PAGE {run}: Checking, then Normal with the incident and OK button hidden.", flush=True)
                assert not answers, answers
                print("PASS The family page sent zero answer posts.", flush=True)
                browser.close()
        finally:
            if tunnel.poll() is None:
                tunnel.terminate()
                tunnel.wait(timeout=5)


if __name__ == "__main__":
    run(*sys.argv[1:])
